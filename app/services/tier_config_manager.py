"""Tier Configuration Manager for managing rate limit tiers."""
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models.config_models import Tier
from app.redis_client import get_redis
from app.logging_config import get_logger
import json

logger = get_logger(__name__)


class TierConfigManager:
    """
    Manages tier configurations: creation, retrieval, updates, and validation.
    
    Implements in-memory caching with 60-second TTL and Redis pub/sub for
    cache invalidation across distributed instances.
    """
    
    # Cache configuration
    CACHE_TTL = 60  # 60 seconds
    CACHE_KEY_PREFIX = "tier:config:"
    PUBSUB_CHANNEL = "tier:updates"
    
    def __init__(self, db_session: Session):
        """
        Initialize Tier Configuration Manager.
        
        Args:
            db_session: SQLAlchemy database session for configuration DB
        """
        self.db = db_session
        self.redis = get_redis()
    
    def create_tier(
        self,
        tier_id: str,
        name: str,
        limit_per_second: Optional[int] = None,
        limit_per_minute: Optional[int] = None,
        limit_per_hour: Optional[int] = None,
        limit_per_day: Optional[int] = None,
        quota_per_billing_period: int = 0,
        billing_period_days: int = 30,
        price_cents: int = 0,
        features: Optional[List[str]] = None
    ) -> Tier:
        """
        Create a new tier with rate limit configuration.
        
        Validates that all limits are positive integers and monotonically increasing.
        
        Args:
            tier_id: Unique identifier for the tier
            name: Display name for the tier
            limit_per_second: Maximum requests per second (optional)
            limit_per_minute: Maximum requests per minute (optional)
            limit_per_hour: Maximum requests per hour (optional)
            limit_per_day: Maximum requests per day (optional)
            quota_per_billing_period: Total requests allowed per billing period
            billing_period_days: Length of billing period in days
            price_cents: Price in cents
            features: List of feature names (optional)
        
        Returns:
            Created Tier model
        
        Raises:
            ValueError: If validation fails
            
        Requirements: 2.1, 2.5
        """
        # Validate configuration
        self._validate_tier_config(
            limit_per_second=limit_per_second,
            limit_per_minute=limit_per_minute,
            limit_per_hour=limit_per_hour,
            limit_per_day=limit_per_day,
            quota_per_billing_period=quota_per_billing_period,
            billing_period_days=billing_period_days,
            price_cents=price_cents
        )
        
        # Create tier
        tier = Tier(
            id=tier_id,
            name=name,
            limit_per_second=limit_per_second,
            limit_per_minute=limit_per_minute,
            limit_per_hour=limit_per_hour,
            limit_per_day=limit_per_day,
            quota_per_billing_period=quota_per_billing_period,
            billing_period_days=billing_period_days,
            price_cents=price_cents,
            features=features or [],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        
        try:
            self.db.add(tier)
            self.db.commit()
            self.db.refresh(tier)
            
            # Cache the new tier
            self._cache_tier(tier)
            
            logger.info(
                'Tier created',
                extra={
                    'extra_fields': {
                        'tier_id': tier_id,
                        'name': name,
                        'quota': quota_per_billing_period
                    }
                }
            )
            
            return tier
            
        except IntegrityError as e:
            self.db.rollback()
            logger.error(f'Failed to create tier: {str(e)}')
            raise ValueError(f'Tier with ID {tier_id} already exists')
    
    def get_tier(self, tier_id: str) -> Optional[Tier]:
        """
        Retrieve a tier by ID.
        
        Uses Redis cache with 60-second TTL for performance.
        
        Args:
            tier_id: ID of the tier to retrieve
        
        Returns:
            Tier model if found, None otherwise
            
        Requirements: 2.1
        """
        # Try cache first
        cached_tier = self._get_cached_tier(tier_id)
        if cached_tier:
            return cached_tier
        
        # Query database
        tier = self.db.query(Tier).filter(Tier.id == tier_id).first()
        
        if tier:
            # Cache for future requests
            self._cache_tier(tier)
            
            logger.debug(
                'Tier retrieved',
                extra={'extra_fields': {'tier_id': tier_id}}
            )
        
        return tier
    
    def update_tier(
        self,
        tier_id: str,
        name: Optional[str] = None,
        limit_per_second: Optional[int] = None,
        limit_per_minute: Optional[int] = None,
        limit_per_hour: Optional[int] = None,
        limit_per_day: Optional[int] = None,
        quota_per_billing_period: Optional[int] = None,
        billing_period_days: Optional[int] = None,
        price_cents: Optional[int] = None,
        features: Optional[List[str]] = None
    ) -> Optional[Tier]:
        """
        Update an existing tier configuration.
        
        Only updates provided fields. Validates configuration and publishes
        update notification for cache invalidation.
        
        Args:
            tier_id: ID of the tier to update
            name: New display name (optional)
            limit_per_second: New per-second limit (optional)
            limit_per_minute: New per-minute limit (optional)
            limit_per_hour: New per-hour limit (optional)
            limit_per_day: New per-day limit (optional)
            quota_per_billing_period: New billing period quota (optional)
            billing_period_days: New billing period length (optional)
            price_cents: New price (optional)
            features: New features list (optional)
        
        Returns:
            Updated Tier model if found, None otherwise
        
        Raises:
            ValueError: If validation fails
            
        Requirements: 2.2
        """
        tier = self.db.query(Tier).filter(Tier.id == tier_id).first()
        
        if not tier:
            logger.warning(f'Attempted to update non-existent tier: {tier_id}')
            return None
        
        # Build update dict with current values as defaults
        update_config = {
            'limit_per_second': limit_per_second if limit_per_second is not None else tier.limit_per_second,
            'limit_per_minute': limit_per_minute if limit_per_minute is not None else tier.limit_per_minute,
            'limit_per_hour': limit_per_hour if limit_per_hour is not None else tier.limit_per_hour,
            'limit_per_day': limit_per_day if limit_per_day is not None else tier.limit_per_day,
            'quota_per_billing_period': quota_per_billing_period if quota_per_billing_period is not None else tier.quota_per_billing_period,
            'billing_period_days': billing_period_days if billing_period_days is not None else tier.billing_period_days,
            'price_cents': price_cents if price_cents is not None else tier.price_cents
        }
        
        # Validate the complete configuration
        self._validate_tier_config(**update_config)
        
        # Apply updates
        if name is not None:
            tier.name = name
        if limit_per_second is not None:
            tier.limit_per_second = limit_per_second
        if limit_per_minute is not None:
            tier.limit_per_minute = limit_per_minute
        if limit_per_hour is not None:
            tier.limit_per_hour = limit_per_hour
        if limit_per_day is not None:
            tier.limit_per_day = limit_per_day
        if quota_per_billing_period is not None:
            tier.quota_per_billing_period = quota_per_billing_period
        if billing_period_days is not None:
            tier.billing_period_days = billing_period_days
        if price_cents is not None:
            tier.price_cents = price_cents
        if features is not None:
            tier.features = features
        
        tier.updated_at = datetime.utcnow()
        
        try:
            self.db.commit()
            self.db.refresh(tier)
            
            # Invalidate cache and publish update
            self._invalidate_cache(tier_id)
            self._publish_tier_update(tier_id)
            
            logger.info(
                'Tier updated',
                extra={
                    'extra_fields': {
                        'tier_id': tier_id,
                        'updated_at': tier.updated_at.isoformat()
                    }
                }
            )
            
            return tier
            
        except Exception as e:
            self.db.rollback()
            logger.error(f'Failed to update tier {tier_id}: {str(e)}')
            raise
    
    def list_tiers(self) -> List[Tier]:
        """
        List all available tiers.
        
        Returns:
            List of all Tier models
            
        Requirements: 2.1
        """
        tiers = self.db.query(Tier).order_by(Tier.price_cents).all()
        
        logger.debug(
            'Listed tiers',
            extra={'extra_fields': {'count': len(tiers)}}
        )
        
        return tiers
    
    def delete_tier(self, tier_id: str) -> bool:
        """
        Delete a tier.
        
        Note: This will fail if any API keys or subscriptions reference this tier
        due to foreign key constraints.
        
        Args:
            tier_id: ID of the tier to delete
        
        Returns:
            True if deleted, False if not found
        
        Raises:
            IntegrityError: If tier is still referenced by API keys or subscriptions
        """
        tier = self.db.query(Tier).filter(Tier.id == tier_id).first()
        
        if not tier:
            logger.warning(f'Attempted to delete non-existent tier: {tier_id}')
            return False
        
        try:
            self.db.delete(tier)
            self.db.commit()
            
            # Invalidate cache
            self._invalidate_cache(tier_id)
            self._publish_tier_update(tier_id)
            
            logger.info(
                'Tier deleted',
                extra={'extra_fields': {'tier_id': tier_id}}
            )
            
            return True
            
        except IntegrityError as e:
            self.db.rollback()
            logger.error(f'Failed to delete tier {tier_id}: {str(e)}')
            raise ValueError(f'Cannot delete tier {tier_id}: still in use by API keys or subscriptions')
    
    def _validate_tier_config(
        self,
        limit_per_second: Optional[int] = None,
        limit_per_minute: Optional[int] = None,
        limit_per_hour: Optional[int] = None,
        limit_per_day: Optional[int] = None,
        quota_per_billing_period: int = 0,
        billing_period_days: int = 30,
        price_cents: int = 0
    ):
        """
        Validate tier configuration.
        
        Ensures:
        - All limits are positive integers or None
        - Limits are monotonically increasing (second <= minute <= hour <= day)
        - Quota and billing period are positive
        
        Args:
            limit_per_second: Per-second limit
            limit_per_minute: Per-minute limit
            limit_per_hour: Per-hour limit
            limit_per_day: Per-day limit
            quota_per_billing_period: Billing period quota
            billing_period_days: Billing period length
            price_cents: Price in cents
        
        Raises:
            ValueError: If validation fails
            
        Requirements: 2.5
        """
        # Validate positive integers
        limits = {
            'limit_per_second': limit_per_second,
            'limit_per_minute': limit_per_minute,
            'limit_per_hour': limit_per_hour,
            'limit_per_day': limit_per_day
        }
        
        for name, value in limits.items():
            if value is not None and (not isinstance(value, int) or value <= 0):
                raise ValueError(f'{name} must be a positive integer, got {value}')
        
        # Validate quota and billing period
        if not isinstance(quota_per_billing_period, int) or quota_per_billing_period <= 0:
            raise ValueError(f'quota_per_billing_period must be a positive integer, got {quota_per_billing_period}')
        
        if not isinstance(billing_period_days, int) or billing_period_days <= 0:
            raise ValueError(f'billing_period_days must be a positive integer, got {billing_period_days}')
        
        if not isinstance(price_cents, int) or price_cents < 0:
            raise ValueError(f'price_cents must be a non-negative integer, got {price_cents}')
        
        # Validate monotonic limits
        if limit_per_second is not None and limit_per_minute is not None:
            if limit_per_second > limit_per_minute:
                raise ValueError(
                    f'limit_per_second ({limit_per_second}) must be <= limit_per_minute ({limit_per_minute})'
                )
        
        if limit_per_minute is not None and limit_per_hour is not None:
            if limit_per_minute > limit_per_hour:
                raise ValueError(
                    f'limit_per_minute ({limit_per_minute}) must be <= limit_per_hour ({limit_per_hour})'
                )
        
        if limit_per_hour is not None and limit_per_day is not None:
            if limit_per_hour > limit_per_day:
                raise ValueError(
                    f'limit_per_hour ({limit_per_hour}) must be <= limit_per_day ({limit_per_day})'
                )
    
    def _cache_tier(self, tier: Tier):
        """
        Cache a tier configuration in Redis.
        
        Args:
            tier: Tier model to cache
        """
        try:
            cache_key = f"{self.CACHE_KEY_PREFIX}{tier.id}"
            
            # Serialize tier data
            tier_data = {
                'id': tier.id,
                'name': tier.name,
                'limit_per_second': tier.limit_per_second,
                'limit_per_minute': tier.limit_per_minute,
                'limit_per_hour': tier.limit_per_hour,
                'limit_per_day': tier.limit_per_day,
                'quota_per_billing_period': tier.quota_per_billing_period,
                'billing_period_days': tier.billing_period_days,
                'price_cents': tier.price_cents,
                'features': tier.features,
                'updated_at': tier.updated_at.isoformat()
            }
            
            self.redis.setex(
                cache_key,
                self.CACHE_TTL,
                json.dumps(tier_data)
            )
            
        except Exception as e:
            # Cache failure should not break functionality
            logger.warning(f'Failed to cache tier: {str(e)}')
    
    def _get_cached_tier(self, tier_id: str) -> Optional[Tier]:
        """
        Retrieve a tier from cache.
        
        Args:
            tier_id: ID of the tier to retrieve
        
        Returns:
            Tier model if cached, None otherwise
        """
        try:
            cache_key = f"{self.CACHE_KEY_PREFIX}{tier_id}"
            cached_data = self.redis.get(cache_key)
            
            if cached_data:
                tier_dict = json.loads(cached_data)
                
                # Reconstruct Tier object (not attached to session)
                tier = Tier(
                    id=tier_dict['id'],
                    name=tier_dict['name'],
                    limit_per_second=tier_dict['limit_per_second'],
                    limit_per_minute=tier_dict['limit_per_minute'],
                    limit_per_hour=tier_dict['limit_per_hour'],
                    limit_per_day=tier_dict['limit_per_day'],
                    quota_per_billing_period=tier_dict['quota_per_billing_period'],
                    billing_period_days=tier_dict['billing_period_days'],
                    price_cents=tier_dict['price_cents'],
                    features=tier_dict['features']
                )
                
                return tier
            
        except Exception as e:
            # Cache failure should not break functionality
            logger.warning(f'Failed to retrieve cached tier: {str(e)}')
        
        return None
    
    def _invalidate_cache(self, tier_id: str):
        """
        Invalidate cached tier data.
        
        Args:
            tier_id: ID of the tier to invalidate
        """
        try:
            cache_key = f"{self.CACHE_KEY_PREFIX}{tier_id}"
            self.redis.delete(cache_key)
            
        except Exception as e:
            # Cache failure should not break functionality
            logger.warning(f'Failed to invalidate tier cache: {str(e)}')
    
    def _publish_tier_update(self, tier_id: str):
        """
        Publish tier update notification to Redis pub/sub.
        
        This allows distributed instances to invalidate their caches.
        
        Args:
            tier_id: ID of the updated tier
            
        Requirements: 2.2
        """
        try:
            message = json.dumps({
                'tier_id': tier_id,
                'timestamp': datetime.utcnow().isoformat()
            })
            
            self.redis.publish(self.PUBSUB_CHANNEL, message)
            
            logger.debug(
                'Published tier update',
                extra={'extra_fields': {'tier_id': tier_id}}
            )
            
        except Exception as e:
            # Pub/sub failure should not break functionality
            logger.warning(f'Failed to publish tier update: {str(e)}')
    
    def subscribe_to_updates(self, callback):
        """
        Subscribe to tier update notifications.
        
        This should be run in a background thread to listen for updates
        from other instances and invalidate local cache.
        
        Args:
            callback: Function to call when update received, receives tier_id
            
        Requirements: 2.2
        """
        try:
            pubsub = self.redis.pubsub()
            pubsub.subscribe(self.PUBSUB_CHANNEL)
            
            logger.info('Subscribed to tier updates')
            
            for message in pubsub.listen():
                if message['type'] == 'message':
                    try:
                        data = json.loads(message['data'])
                        tier_id = data['tier_id']
                        
                        # Invalidate local cache
                        self._invalidate_cache(tier_id)
                        
                        # Call callback if provided
                        if callback:
                            callback(tier_id)
                        
                        logger.debug(
                            'Received tier update',
                            extra={'extra_fields': {'tier_id': tier_id}}
                        )
                        
                    except Exception as e:
                        logger.error(f'Failed to process tier update: {str(e)}')
            
        except Exception as e:
            logger.error(f'Failed to subscribe to tier updates: {str(e)}')

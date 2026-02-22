"""API Key Manager for generating, validating, and managing API keys."""
import secrets
import hashlib
from typing import Optional, List
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models.config_models import APIKey, User, Tier
from app.redis_client import get_redis
from app.logging_config import get_logger
import json

logger = get_logger(__name__)


class APIKeyManager:
    """
    Manages API key lifecycle: generation, validation, listing, and revocation.
    
    Implements cryptographic security with SHA-256 hashing and salt.
    Uses Redis caching for performance optimization.
    """
    
    # Cache configuration
    CACHE_TTL = 300  # 5 minutes
    CACHE_KEY_PREFIX = "apikey:hash:"
    
    def __init__(self, db_session: Session):
        """
        Initialize API Key Manager.
        
        Args:
            db_session: SQLAlchemy database session for configuration DB
        """
        self.db = db_session
        self.redis = get_redis()
    
    def generate_key(self, user_identifier: str, tier_id: str) -> tuple[str, APIKey]:
        """
        Generate a new cryptographically secure API key.
        
        Generates a 32-byte random key using secrets module, hashes it with SHA-256
        and a random salt, and stores only the hash in the database.
        
        Args:
            user_identifier: Email or username of the user (will create if doesn't exist)
            tier_id: ID of the tier to associate with the key
        
        Returns:
            Tuple of (raw_key_value, api_key_model)
            The raw key value is only returned once and never stored.
        
        Raises:
            ValueError: If tier doesn't exist
            
        Requirements: 1.1, 1.5
        """
        # Validate tier exists
        tier = self.db.query(Tier).filter(Tier.id == tier_id).first()
        if not tier:
            raise ValueError(f"Tier {tier_id} not found")
        
        # Find or create user by email
        email = user_identifier if '@' in user_identifier else f"{user_identifier}@example.com"
        user = self.db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                email=email,
                created_at=datetime.utcnow()
            )
            self.db.add(user)
            self.db.commit()
            self.db.refresh(user)
        
        user_id = user.id
        
        # Generate 32-byte cryptographically secure random key
        raw_key = secrets.token_urlsafe(32)  # 32 bytes = 256 bits of entropy
        
        # Generate random salt (16 bytes)
        salt = secrets.token_hex(16)  # 16 bytes = 32 hex characters
        
        # Hash the key with salt using SHA-256
        key_hash = self._hash_key(raw_key, salt)
        
        # Create API key record
        api_key = APIKey(
            user_id=user_id,
            tier_id=tier_id,
            key_hash=key_hash,
            salt=salt,
            is_active=True,
            created_at=datetime.utcnow()
        )
        
        try:
            self.db.add(api_key)
            self.db.commit()
            self.db.refresh(api_key)
            
            logger.info(
                'API key generated',
                extra={
                    'extra_fields': {
                        'key_id': str(api_key.id),
                        'user_id': str(user_id),
                        'tier_id': tier_id
                    }
                }
            )
            
            return raw_key, api_key
            
        except IntegrityError as e:
            self.db.rollback()
            logger.error(f'Failed to generate API key: {str(e)}')
            raise ValueError('Failed to generate unique API key')
    
    def _hash_key(self, raw_key: str, salt: str) -> str:
        """
        Hash a raw key with salt using SHA-256.
        
        Args:
            raw_key: The raw API key value
            salt: Random salt value
        
        Returns:
            Hex-encoded SHA-256 hash (64 characters)
        """
        # Combine key and salt
        salted_key = f"{raw_key}{salt}".encode('utf-8')
        
        # Hash with SHA-256
        hash_obj = hashlib.sha256(salted_key)
        
        # Return hex digest (64 characters)
        return hash_obj.hexdigest()
    
    def validate_key(self, raw_key: str) -> Optional[APIKey]:
        """
        Validate an API key and return associated metadata.
        
        Checks if the key exists, is active, and returns user and tier information.
        Uses Redis cache for performance optimization.
        
        Args:
            raw_key: The raw API key value to validate
        
        Returns:
            APIKey model if valid and active, None otherwise
            
        Requirements: 1.2
        """
        if not raw_key:
            return None
        
        # Try to find the key by trying all possible salts
        # We need to query all active keys and check hashes
        # This is not efficient, so we'll use a different approach:
        # Store a mapping in cache or use a different lookup strategy
        
        # For now, we'll query all active keys and check each one
        # In production, consider storing raw_key_hash -> key_id mapping
        active_keys = self.db.query(APIKey).filter(APIKey.is_active == True).all()
        
        for api_key in active_keys:
            # Check if this key matches
            computed_hash = self._hash_key(raw_key, api_key.salt)
            if computed_hash == api_key.key_hash:
                # Found matching key - cache it
                self._cache_key(api_key)
                
                logger.debug(
                    'API key validated',
                    extra={
                        'extra_fields': {
                            'key_id': str(api_key.id),
                            'user_id': str(api_key.user_id),
                            'tier_id': api_key.tier_id
                        }
                    }
                )
                
                return api_key
        
        logger.warning('Invalid API key attempted')
        return None
    
    def get_key_by_id(self, key_id: str) -> Optional[APIKey]:
        """
        Retrieve an API key by its ID.
        
        Args:
            key_id: UUID of the API key
        
        Returns:
            APIKey model if found, None otherwise
        """
        return self.db.query(APIKey).filter(APIKey.id == key_id).first()
    
    def list_keys(self, user_identifier: str) -> List[APIKey]:
        """
        List all active API keys for a user.
        
        Returns only active keys with their metadata (creation date, tier).
        Does not return key values or hashes.
        
        Args:
            user_identifier: Email or UUID of the user
        
        Returns:
            List of active APIKey models
            
        Requirements: 1.3
        """
        # Find user by email or UUID
        if '@' in user_identifier:
            user = self.db.query(User).filter(User.email == user_identifier).first()
            if not user:
                return []
            user_id = user.id
        else:
            # Try as email first, then as UUID
            email = f"{user_identifier}@example.com"
            user = self.db.query(User).filter(User.email == email).first()
            if not user:
                return []
            user_id = user.id
        
        keys = self.db.query(APIKey).filter(
            APIKey.user_id == user_id,
            APIKey.is_active == True
        ).order_by(APIKey.created_at.desc()).all()
        
        logger.debug(
            'Listed API keys',
            extra={
                'extra_fields': {
                    'user_id': str(user_id),
                    'count': len(keys)
                }
            }
        )
        
        return keys
    
    def revoke_key(self, key_id: str) -> bool:
        """
        Revoke an API key immediately.
        
        Sets the key as inactive and updates cache to ensure immediate effect.
        
        Args:
            key_id: UUID of the API key to revoke
        
        Returns:
            True if key was revoked, False if key not found
            
        Requirements: 1.4
        """
        api_key = self.db.query(APIKey).filter(APIKey.id == key_id).first()
        
        if not api_key:
            logger.warning(f'Attempted to revoke non-existent key: {key_id}')
            return False
        
        if not api_key.is_active:
            logger.info(f'Key already revoked: {key_id}')
            return True
        
        # Revoke the key
        api_key.is_active = False
        api_key.revoked_at = datetime.utcnow()
        
        try:
            self.db.commit()
            
            # Invalidate cache
            self._invalidate_cache(api_key)
            
            logger.info(
                'API key revoked',
                extra={
                    'extra_fields': {
                        'key_id': str(key_id),
                        'user_id': str(api_key.user_id)
                    }
                }
            )
            
            return True
            
        except Exception as e:
            self.db.rollback()
            logger.error(f'Failed to revoke key {key_id}: {str(e)}')
            raise
    
    def _cache_key(self, api_key: APIKey):
        """
        Cache an API key in Redis for fast lookup.
        
        Args:
            api_key: APIKey model to cache
        """
        try:
            cache_key = f"{self.CACHE_KEY_PREFIX}{api_key.key_hash}"
            
            # Serialize key data
            key_data = {
                'id': str(api_key.id),
                'user_id': str(api_key.user_id),
                'tier_id': api_key.tier_id,
                'is_active': api_key.is_active,
                'created_at': api_key.created_at.isoformat()
            }
            
            self.redis.setex(
                cache_key,
                self.CACHE_TTL,
                json.dumps(key_data)
            )
            
        except Exception as e:
            # Cache failure should not break functionality
            logger.warning(f'Failed to cache API key: {str(e)}')
    
    def _invalidate_cache(self, api_key: APIKey):
        """
        Invalidate cached API key data.
        
        Args:
            api_key: APIKey model to invalidate
        """
        try:
            cache_key = f"{self.CACHE_KEY_PREFIX}{api_key.key_hash}"
            self.redis.delete(cache_key)
            
        except Exception as e:
            # Cache failure should not break functionality
            logger.warning(f'Failed to invalidate API key cache: {str(e)}')

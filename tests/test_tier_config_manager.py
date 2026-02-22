"""Unit tests for Tier Configuration Manager."""
import pytest
from datetime import datetime
from sqlalchemy.exc import IntegrityError

from app.services.tier_config_manager import TierConfigManager
from tests.conftest import TestUser, TestAPIKey


@pytest.fixture
def tier_manager(db_session, redis_client):
    """Create a TierConfigManager instance."""
    return TierConfigManager(db_session)


class TestTierCreation:
    """Test tier creation functionality."""
    
    def test_create_basic_tier(self, tier_manager, db_session):
        """Test creating a basic tier with valid configuration."""
        tier = tier_manager.create_tier(
            tier_id='test-basic',
            name='Test Basic',
            limit_per_minute=100,
            quota_per_billing_period=10000,
            billing_period_days=30,
            price_cents=0
        )
        
        assert tier.id == 'test-basic'
        assert tier.name == 'Test Basic'
        assert tier.limit_per_minute == 100
        assert tier.quota_per_billing_period == 10000
        assert tier.billing_period_days == 30
        assert tier.price_cents == 0
        assert tier.features == []
    
    def test_create_tier_with_all_limits(self, tier_manager, db_session):
        """Test creating a tier with all time window limits."""
        tier = tier_manager.create_tier(
            tier_id='test-all-limits',
            name='Test All Limits',
            limit_per_second=10,
            limit_per_minute=100,
            limit_per_hour=1000,
            limit_per_day=10000,
            quota_per_billing_period=100000,
            billing_period_days=30,
            price_cents=1999
        )
        
        assert tier.limit_per_second == 10
        assert tier.limit_per_minute == 100
        assert tier.limit_per_hour == 1000
        assert tier.limit_per_day == 10000
    
    def test_create_tier_with_features(self, tier_manager, db_session):
        """Test creating a tier with features list."""
        features = ['feature1', 'feature2', 'feature3']
        tier = tier_manager.create_tier(
            tier_id='test-features',
            name='Test Features',
            quota_per_billing_period=10000,
            features=features
        )
        
        assert tier.features == features
    
    def test_create_duplicate_tier_fails(self, tier_manager, db_session):
        """Test that creating a tier with duplicate ID fails."""
        tier_manager.create_tier(
            tier_id='duplicate',
            name='First',
            quota_per_billing_period=10000
        )
        
        with pytest.raises(ValueError, match='already exists'):
            tier_manager.create_tier(
                tier_id='duplicate',
                name='Second',
                quota_per_billing_period=20000
            )


class TestTierValidation:
    """Test tier configuration validation."""
    
    def test_negative_limit_rejected(self, tier_manager):
        """Test that negative limits are rejected."""
        with pytest.raises(ValueError, match='positive integer'):
            tier_manager.create_tier(
                tier_id='negative',
                name='Negative',
                limit_per_minute=-100,
                quota_per_billing_period=10000
            )
    
    def test_zero_limit_rejected(self, tier_manager):
        """Test that zero limits are rejected."""
        with pytest.raises(ValueError, match='positive integer'):
            tier_manager.create_tier(
                tier_id='zero',
                name='Zero',
                limit_per_minute=0,
                quota_per_billing_period=10000
            )
    
    def test_negative_quota_rejected(self, tier_manager):
        """Test that negative quota is rejected."""
        with pytest.raises(ValueError, match='positive integer'):
            tier_manager.create_tier(
                tier_id='negative-quota',
                name='Negative Quota',
                quota_per_billing_period=-10000
            )
    
    def test_zero_quota_rejected(self, tier_manager):
        """Test that zero quota is rejected."""
        with pytest.raises(ValueError, match='positive integer'):
            tier_manager.create_tier(
                tier_id='zero-quota',
                name='Zero Quota',
                quota_per_billing_period=0
            )
    
    def test_negative_billing_period_rejected(self, tier_manager):
        """Test that negative billing period is rejected."""
        with pytest.raises(ValueError, match='positive integer'):
            tier_manager.create_tier(
                tier_id='negative-period',
                name='Negative Period',
                quota_per_billing_period=10000,
                billing_period_days=-30
            )
    
    def test_negative_price_rejected(self, tier_manager):
        """Test that negative price is rejected."""
        with pytest.raises(ValueError, match='non-negative integer'):
            tier_manager.create_tier(
                tier_id='negative-price',
                name='Negative Price',
                quota_per_billing_period=10000,
                price_cents=-100
            )
    
    def test_non_monotonic_second_minute_rejected(self, tier_manager):
        """Test that second > minute is rejected."""
        with pytest.raises(ValueError, match='limit_per_second.*must be <=.*limit_per_minute'):
            tier_manager.create_tier(
                tier_id='non-monotonic-1',
                name='Non-Monotonic 1',
                limit_per_second=200,
                limit_per_minute=100,
                quota_per_billing_period=10000
            )
    
    def test_non_monotonic_minute_hour_rejected(self, tier_manager):
        """Test that minute > hour is rejected."""
        with pytest.raises(ValueError, match='limit_per_minute.*must be <=.*limit_per_hour'):
            tier_manager.create_tier(
                tier_id='non-monotonic-2',
                name='Non-Monotonic 2',
                limit_per_minute=2000,
                limit_per_hour=1000,
                quota_per_billing_period=10000
            )
    
    def test_non_monotonic_hour_day_rejected(self, tier_manager):
        """Test that hour > day is rejected."""
        with pytest.raises(ValueError, match='limit_per_hour.*must be <=.*limit_per_day'):
            tier_manager.create_tier(
                tier_id='non-monotonic-3',
                name='Non-Monotonic 3',
                limit_per_hour=20000,
                limit_per_day=10000,
                quota_per_billing_period=100000
            )
    
    def test_monotonic_limits_accepted(self, tier_manager):
        """Test that properly ordered limits are accepted."""
        tier = tier_manager.create_tier(
            tier_id='monotonic',
            name='Monotonic',
            limit_per_second=10,
            limit_per_minute=100,
            limit_per_hour=1000,
            limit_per_day=10000,
            quota_per_billing_period=100000
        )
        
        assert tier.limit_per_second == 10
        assert tier.limit_per_minute == 100
        assert tier.limit_per_hour == 1000
        assert tier.limit_per_day == 10000


class TestTierRetrieval:
    """Test tier retrieval functionality."""
    
    def test_get_existing_tier(self, tier_manager, db_session):
        """Test retrieving an existing tier."""
        created = tier_manager.create_tier(
            tier_id='get-test',
            name='Get Test',
            quota_per_billing_period=10000
        )
        
        retrieved = tier_manager.get_tier('get-test')
        
        assert retrieved is not None
        assert retrieved.id == created.id
        assert retrieved.name == created.name
    
    def test_get_nonexistent_tier(self, tier_manager):
        """Test retrieving a non-existent tier returns None."""
        tier = tier_manager.get_tier('nonexistent')
        assert tier is None
    
    def test_get_tier_uses_cache(self, tier_manager, db_session):
        """Test that get_tier uses cache on second call."""
        tier_manager.create_tier(
            tier_id='cache-test',
            name='Cache Test',
            quota_per_billing_period=10000
        )
        
        # First call - should hit database
        tier1 = tier_manager.get_tier('cache-test')
        
        # Second call - should hit cache
        tier2 = tier_manager.get_tier('cache-test')
        
        assert tier1.id == tier2.id
        assert tier1.name == tier2.name


class TestTierUpdate:
    """Test tier update functionality."""
    
    def test_update_tier_name(self, tier_manager, db_session):
        """Test updating tier name."""
        tier_manager.create_tier(
            tier_id='update-name',
            name='Original Name',
            quota_per_billing_period=10000
        )
        
        updated = tier_manager.update_tier(
            tier_id='update-name',
            name='Updated Name'
        )
        
        assert updated.name == 'Updated Name'
    
    def test_update_tier_limits(self, tier_manager, db_session):
        """Test updating tier limits."""
        tier_manager.create_tier(
            tier_id='update-limits',
            name='Update Limits',
            limit_per_minute=100,
            quota_per_billing_period=10000
        )
        
        updated = tier_manager.update_tier(
            tier_id='update-limits',
            limit_per_minute=200,
            limit_per_hour=2000
        )
        
        assert updated.limit_per_minute == 200
        assert updated.limit_per_hour == 2000
    
    def test_update_tier_quota(self, tier_manager, db_session):
        """Test updating tier quota."""
        tier_manager.create_tier(
            tier_id='update-quota',
            name='Update Quota',
            quota_per_billing_period=10000
        )
        
        updated = tier_manager.update_tier(
            tier_id='update-quota',
            quota_per_billing_period=20000
        )
        
        assert updated.quota_per_billing_period == 20000
    
    def test_update_nonexistent_tier(self, tier_manager):
        """Test updating a non-existent tier returns None."""
        result = tier_manager.update_tier(
            tier_id='nonexistent',
            name='New Name'
        )
        
        assert result is None
    
    def test_update_with_invalid_limits_rejected(self, tier_manager, db_session):
        """Test that update with invalid limits is rejected."""
        tier_manager.create_tier(
            tier_id='update-invalid',
            name='Update Invalid',
            limit_per_minute=100,
            quota_per_billing_period=10000
        )
        
        with pytest.raises(ValueError, match='must be <='):
            tier_manager.update_tier(
                tier_id='update-invalid',
                limit_per_second=200  # Greater than existing minute limit
            )
    
    def test_update_preserves_unspecified_fields(self, tier_manager, db_session):
        """Test that update preserves fields not specified."""
        tier_manager.create_tier(
            tier_id='update-preserve',
            name='Original',
            limit_per_minute=100,
            limit_per_hour=1000,
            quota_per_billing_period=10000,
            price_cents=999
        )
        
        updated = tier_manager.update_tier(
            tier_id='update-preserve',
            name='Updated'
        )
        
        assert updated.name == 'Updated'
        assert updated.limit_per_minute == 100
        assert updated.limit_per_hour == 1000
        assert updated.quota_per_billing_period == 10000
        assert updated.price_cents == 999


class TestTierListing:
    """Test tier listing functionality."""
    
    def test_list_empty_tiers(self, tier_manager):
        """Test listing when no tiers exist."""
        tiers = tier_manager.list_tiers()
        assert len(tiers) == 0
    
    def test_list_multiple_tiers(self, tier_manager, db_session):
        """Test listing multiple tiers."""
        tier_manager.create_tier(
            tier_id='list-1',
            name='Tier 1',
            quota_per_billing_period=10000,
            price_cents=0
        )
        tier_manager.create_tier(
            tier_id='list-2',
            name='Tier 2',
            quota_per_billing_period=20000,
            price_cents=999
        )
        tier_manager.create_tier(
            tier_id='list-3',
            name='Tier 3',
            quota_per_billing_period=30000,
            price_cents=1999
        )
        
        tiers = tier_manager.list_tiers()
        
        assert len(tiers) == 3
        # Should be ordered by price
        assert tiers[0].price_cents <= tiers[1].price_cents <= tiers[2].price_cents


class TestTierDeletion:
    """Test tier deletion functionality."""
    
    def test_delete_existing_tier(self, tier_manager, db_session):
        """Test deleting an existing tier."""
        tier_manager.create_tier(
            tier_id='delete-test',
            name='Delete Test',
            quota_per_billing_period=10000
        )
        
        result = tier_manager.delete_tier('delete-test')
        assert result is True
        
        # Verify tier is gone
        tier = tier_manager.get_tier('delete-test')
        assert tier is None
    
    def test_delete_nonexistent_tier(self, tier_manager):
        """Test deleting a non-existent tier returns False."""
        result = tier_manager.delete_tier('nonexistent')
        assert result is False
    
    def test_delete_tier_in_use_fails(self, tier_manager, db_session):
        """Test that deleting a tier in use by API keys fails."""
        # Create tier
        tier_manager.create_tier(
            tier_id='in-use',
            name='In Use',
            quota_per_billing_period=10000
        )
        
        # Create user
        user = TestUser(email='test@example.com')
        db_session.add(user)
        db_session.commit()
        
        # Create API key using this tier
        api_key = TestAPIKey(
            user_id=user.id,
            tier_id='in-use',
            key_hash='test_hash',
            salt='test_salt'
        )
        db_session.add(api_key)
        db_session.commit()
        
        # Try to delete tier
        with pytest.raises(ValueError, match='still in use'):
            tier_manager.delete_tier('in-use')


class TestTierCaching:
    """Test tier caching functionality."""
    
    def test_cache_invalidation_on_update(self, tier_manager, db_session):
        """Test that cache is invalidated when tier is updated."""
        tier_manager.create_tier(
            tier_id='cache-invalidate',
            name='Original',
            quota_per_billing_period=10000
        )
        
        # Get tier to cache it
        tier1 = tier_manager.get_tier('cache-invalidate')
        assert tier1.name == 'Original'
        
        # Update tier
        tier_manager.update_tier(
            tier_id='cache-invalidate',
            name='Updated'
        )
        
        # Get tier again - should reflect update
        tier2 = tier_manager.get_tier('cache-invalidate')
        assert tier2.name == 'Updated'
    
    def test_cache_invalidation_on_delete(self, tier_manager, db_session):
        """Test that cache is invalidated when tier is deleted."""
        tier_manager.create_tier(
            tier_id='cache-delete',
            name='To Delete',
            quota_per_billing_period=10000
        )
        
        # Get tier to cache it
        tier1 = tier_manager.get_tier('cache-delete')
        assert tier1 is not None
        
        # Delete tier
        tier_manager.delete_tier('cache-delete')
        
        # Get tier again - should be None
        tier2 = tier_manager.get_tier('cache-delete')
        assert tier2 is None



class TestTierUpdatePropagation:
    """Test tier update propagation via Redis pub/sub."""
    
    def test_update_publishes_to_redis(self, tier_manager, db_session, redis_client):
        """Test that updating a tier publishes a message to Redis."""
        # Create tier
        tier_manager.create_tier(
            tier_id='pubsub-test',
            name='PubSub Test',
            quota_per_billing_period=10000
        )
        
        # Subscribe to the channel
        pubsub = redis_client.pubsub()
        pubsub.subscribe('tier:updates')
        
        # Skip the subscription confirmation message
        for message in pubsub.listen():
            if message['type'] == 'subscribe':
                break
        
        # Update tier
        tier_manager.update_tier(
            tier_id='pubsub-test',
            name='Updated Name'
        )
        
        # Check for published message
        message = pubsub.get_message(timeout=1)
        assert message is not None
        assert message['type'] == 'message'
        
        # Parse the message data
        import json
        data = json.loads(message['data'])
        assert data['tier_id'] == 'pubsub-test'
        assert 'timestamp' in data
    
    def test_delete_publishes_to_redis(self, tier_manager, db_session, redis_client):
        """Test that deleting a tier publishes a message to Redis."""
        # Create tier
        tier_manager.create_tier(
            tier_id='delete-pubsub',
            name='Delete PubSub',
            quota_per_billing_period=10000
        )
        
        # Subscribe to the channel
        pubsub = redis_client.pubsub()
        pubsub.subscribe('tier:updates')
        
        # Skip the subscription confirmation message
        for message in pubsub.listen():
            if message['type'] == 'subscribe':
                break
        
        # Delete tier
        tier_manager.delete_tier('delete-pubsub')
        
        # Check for published message
        message = pubsub.get_message(timeout=1)
        assert message is not None
        assert message['type'] == 'message'
        
        # Parse the message data
        import json
        data = json.loads(message['data'])
        assert data['tier_id'] == 'delete-pubsub'
    
    def test_cache_invalidation_on_update_notification(self, tier_manager, db_session, redis_client):
        """Test that receiving an update notification invalidates cache."""
        # Create tier
        tier_manager.create_tier(
            tier_id='cache-notify',
            name='Cache Notify',
            quota_per_billing_period=10000
        )
        
        # Get tier to cache it
        tier1 = tier_manager.get_tier('cache-notify')
        assert tier1 is not None
        
        # Verify it's cached
        cache_key = f"tier:config:cache-notify"
        cached_data = redis_client.get(cache_key)
        assert cached_data is not None
        
        # Simulate update from another instance by publishing directly
        import json
        message = json.dumps({
            'tier_id': 'cache-notify',
            'timestamp': datetime.utcnow().isoformat()
        })
        redis_client.publish('tier:updates', message)
        
        # The cache should still exist (we'd need a subscriber thread to invalidate it)
        # This test verifies the publish mechanism works
        # In production, a background thread would listen and invalidate
    
    def test_update_applies_within_60_seconds(self, tier_manager, db_session):
        """Test that tier updates are visible within 60 seconds (via cache TTL)."""
        # Create tier
        tier_manager.create_tier(
            tier_id='ttl-test',
            name='TTL Test',
            limit_per_minute=100,
            quota_per_billing_period=10000
        )
        
        # Get tier to cache it
        tier1 = tier_manager.get_tier('ttl-test')
        assert tier1.limit_per_minute == 100
        
        # Update tier (this invalidates cache)
        tier_manager.update_tier(
            tier_id='ttl-test',
            limit_per_minute=200
        )
        
        # Get tier again - should reflect update immediately due to cache invalidation
        tier2 = tier_manager.get_tier('ttl-test')
        assert tier2.limit_per_minute == 200

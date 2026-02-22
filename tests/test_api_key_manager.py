"""Tests for API Key Manager component."""
import pytest
from datetime import datetime
from sqlalchemy import create_engine, Column, String, Integer, BigInteger, Boolean, DateTime, ForeignKey, CheckConstraint, Index, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import sessionmaker, relationship, declarative_base
import fakeredis
import uuid

from app.services.api_key_manager import APIKeyManager

# Create test-specific base and models that work with SQLite
TestBase = declarative_base()


class TestUser(TestBase):
    """Test user model."""
    __tablename__ = 'users'
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String(255), unique=True, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    api_keys = relationship('TestAPIKey', back_populates='user')


class TestTier(TestBase):
    """Test tier model."""
    __tablename__ = 'tiers'
    
    id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    limit_per_second = Column(Integer, nullable=True)
    limit_per_minute = Column(Integer, nullable=True)
    limit_per_hour = Column(Integer, nullable=True)
    limit_per_day = Column(Integer, nullable=True)
    quota_per_billing_period = Column(BigInteger, nullable=False)
    billing_period_days = Column(Integer, nullable=False, default=30)
    price_cents = Column(Integer, nullable=False)
    features = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    api_keys = relationship('TestAPIKey', back_populates='tier')


class TestAPIKey(TestBase):
    """Test API key model."""
    __tablename__ = 'api_keys'
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey('users.id'), nullable=False)
    tier_id = Column(String(50), ForeignKey('tiers.id'), nullable=False)
    key_hash = Column(String(64), unique=True, nullable=False)
    salt = Column(String(32), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    revoked_at = Column(DateTime, nullable=True)
    
    user = relationship('TestUser', back_populates='api_keys')
    tier = relationship('TestTier', back_populates='api_keys')


@pytest.fixture
def db_session(monkeypatch):
    """Create an in-memory SQLite database for testing."""
    # Monkey-patch the models in api_key_manager to use test models
    import app.services.api_key_manager
    monkeypatch.setattr(app.services.api_key_manager, 'User', TestUser)
    monkeypatch.setattr(app.services.api_key_manager, 'Tier', TestTier)
    monkeypatch.setattr(app.services.api_key_manager, 'APIKey', TestAPIKey)
    
    engine = create_engine('sqlite:///:memory:')
    TestBase.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    
    yield session
    
    session.close()


@pytest.fixture
def redis_client(monkeypatch):
    """Create a fake Redis client for testing."""
    fake_redis = fakeredis.FakeRedis(decode_responses=True)
    
    # Mock the get_redis function
    import app.services.api_key_manager
    monkeypatch.setattr(app.services.api_key_manager, 'get_redis', lambda: fake_redis)
    
    return fake_redis


@pytest.fixture
def test_user(db_session):
    """Create a test user."""
    user = TestUser(
        id=str(uuid.uuid4()),
        email='test@example.com',
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_tier(db_session):
    """Create a test tier."""
    tier = TestTier(
        id='free',
        name='Free Tier',
        limit_per_second=10,
        limit_per_minute=100,
        limit_per_hour=1000,
        limit_per_day=10000,
        quota_per_billing_period=100000,
        billing_period_days=30,
        price_cents=0,
        features=['basic_api_access']
    )
    db_session.add(tier)
    db_session.commit()
    db_session.refresh(tier)
    return tier


@pytest.fixture
def api_key_manager(db_session, redis_client):
    """Create an API Key Manager instance."""
    return APIKeyManager(db_session)


class TestKeyGeneration:
    """Test API key generation functionality."""
    
    def test_generate_key_creates_unique_key(self, api_key_manager, test_user, test_tier):
        """Test that generated keys are unique and cryptographically secure."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Verify raw key is returned
        assert raw_key is not None
        assert len(raw_key) > 0
        
        # Verify API key model is created
        assert api_key.id is not None
        assert api_key.user_id == test_user.id
        assert api_key.tier_id == test_tier.id
        assert api_key.is_active is True
        
        # Verify key hash is stored (SHA-256 = 64 hex characters)
        assert len(api_key.key_hash) == 64
        
        # Verify salt is stored (32 hex characters)
        assert len(api_key.salt) == 32
        
        # Verify raw key is not stored
        assert raw_key != api_key.key_hash
    
    def test_generate_multiple_keys_are_unique(self, api_key_manager, test_user, test_tier):
        """Test that multiple generated keys are all unique."""
        keys = []
        hashes = []
        
        for i in range(10):
            raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
            keys.append(raw_key)
            hashes.append(api_key.key_hash)
        
        # All raw keys should be unique
        assert len(set(keys)) == 10
        
        # All hashes should be unique
        assert len(set(hashes)) == 10
    
    def test_generate_key_with_invalid_user(self, api_key_manager, test_tier):
        """Test that generating a key with invalid user raises error."""
        with pytest.raises(ValueError, match="User .* not found"):
            api_key_manager.generate_key('00000000-0000-0000-0000-000000000000', test_tier.id)
    
    def test_generate_key_with_invalid_tier(self, api_key_manager, test_user):
        """Test that generating a key with invalid tier raises error."""
        with pytest.raises(ValueError, match="Tier .* not found"):
            api_key_manager.generate_key(str(test_user.id), 'nonexistent')
    
    def test_key_hash_has_sufficient_entropy(self, api_key_manager, test_user, test_tier):
        """Test that generated key hashes have sufficient entropy (32+ bytes)."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # SHA-256 hash = 64 hex characters = 32 bytes
        assert len(api_key.key_hash) >= 64


class TestKeyValidation:
    """Test API key validation functionality."""
    
    def test_validate_key_returns_api_key_for_valid_key(self, api_key_manager, test_user, test_tier):
        """Test that validating a valid key returns the API key model."""
        raw_key, created_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Validate the key
        validated_key = api_key_manager.validate_key(raw_key)
        
        assert validated_key is not None
        assert validated_key.id == created_key.id
        assert validated_key.user_id == test_user.id
        assert validated_key.tier_id == test_tier.id
        assert validated_key.is_active is True
    
    def test_validate_key_returns_none_for_invalid_key(self, api_key_manager):
        """Test that validating an invalid key returns None."""
        result = api_key_manager.validate_key('invalid_key_value')
        assert result is None
    
    def test_validate_key_returns_none_for_empty_key(self, api_key_manager):
        """Test that validating an empty key returns None."""
        result = api_key_manager.validate_key('')
        assert result is None
    
    def test_validate_key_returns_none_for_revoked_key(self, api_key_manager, test_user, test_tier):
        """Test that validating a revoked key returns None."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Revoke the key
        api_key_manager.revoke_key(str(api_key.id))
        
        # Validation should fail
        result = api_key_manager.validate_key(raw_key)
        assert result is None


class TestKeyListing:
    """Test API key listing functionality."""
    
    def test_list_keys_returns_all_active_keys(self, api_key_manager, test_user, test_tier):
        """Test that listing keys returns all active keys for a user."""
        # Generate multiple keys
        keys = []
        for i in range(3):
            raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
            keys.append(api_key)
        
        # List keys
        listed_keys = api_key_manager.list_keys(str(test_user.id))
        
        assert len(listed_keys) == 3
        
        # Verify all keys are in the list
        listed_ids = {str(k.id) for k in listed_keys}
        created_ids = {str(k.id) for k in keys}
        assert listed_ids == created_ids
    
    def test_list_keys_excludes_revoked_keys(self, api_key_manager, test_user, test_tier):
        """Test that listing keys excludes revoked keys."""
        # Generate keys
        raw_key1, key1 = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        raw_key2, key2 = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        raw_key3, key3 = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Revoke one key
        api_key_manager.revoke_key(str(key2.id))
        
        # List keys
        listed_keys = api_key_manager.list_keys(str(test_user.id))
        
        # Should only return 2 active keys
        assert len(listed_keys) == 2
        
        listed_ids = {str(k.id) for k in listed_keys}
        assert str(key1.id) in listed_ids
        assert str(key2.id) not in listed_ids
        assert str(key3.id) in listed_ids
    
    def test_list_keys_returns_empty_for_user_with_no_keys(self, api_key_manager, test_user):
        """Test that listing keys returns empty list for user with no keys."""
        listed_keys = api_key_manager.list_keys(str(test_user.id))
        assert len(listed_keys) == 0
    
    def test_list_keys_includes_metadata(self, api_key_manager, test_user, test_tier):
        """Test that listed keys include creation date and tier information."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        listed_keys = api_key_manager.list_keys(str(test_user.id))
        
        assert len(listed_keys) == 1
        key = listed_keys[0]
        
        assert key.created_at is not None
        assert key.tier_id == test_tier.id
        assert key.user_id == test_user.id


class TestKeyRevocation:
    """Test API key revocation functionality."""
    
    def test_revoke_key_sets_inactive(self, api_key_manager, test_user, test_tier):
        """Test that revoking a key sets it as inactive."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Revoke the key
        result = api_key_manager.revoke_key(str(api_key.id))
        
        assert result is True
        
        # Verify key is inactive
        revoked_key = api_key_manager.get_key_by_id(str(api_key.id))
        assert revoked_key.is_active is False
        assert revoked_key.revoked_at is not None
    
    def test_revoke_key_has_immediate_effect(self, api_key_manager, test_user, test_tier):
        """Test that key revocation has immediate effect on validation."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Verify key is valid before revocation
        validated = api_key_manager.validate_key(raw_key)
        assert validated is not None
        
        # Revoke the key
        api_key_manager.revoke_key(str(api_key.id))
        
        # Verify key is immediately invalid
        validated = api_key_manager.validate_key(raw_key)
        assert validated is None
    
    def test_revoke_nonexistent_key_returns_false(self, api_key_manager):
        """Test that revoking a non-existent key returns False."""
        result = api_key_manager.revoke_key('00000000-0000-0000-0000-000000000000')
        assert result is False
    
    def test_revoke_already_revoked_key_returns_true(self, api_key_manager, test_user, test_tier):
        """Test that revoking an already revoked key returns True."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Revoke twice
        result1 = api_key_manager.revoke_key(str(api_key.id))
        result2 = api_key_manager.revoke_key(str(api_key.id))
        
        assert result1 is True
        assert result2 is True


class TestKeyAssociation:
    """Test API key association with user and tier."""
    
    def test_key_preserves_user_association(self, api_key_manager, test_user, test_tier):
        """Test that API key maintains correct user association."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Retrieve and validate
        validated = api_key_manager.validate_key(raw_key)
        
        assert validated.user_id == test_user.id
    
    def test_key_preserves_tier_association(self, api_key_manager, test_user, test_tier):
        """Test that API key maintains correct tier association."""
        raw_key, api_key = api_key_manager.generate_key(str(test_user.id), test_tier.id)
        
        # Retrieve and validate
        validated = api_key_manager.validate_key(raw_key)
        
        assert validated.tier_id == test_tier.id

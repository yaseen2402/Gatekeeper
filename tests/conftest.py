"""Shared test fixtures for all tests."""
import pytest
from datetime import datetime
from sqlalchemy import create_engine, Column, String, Integer, BigInteger, Boolean, DateTime, ForeignKey, CheckConstraint, Index, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import sessionmaker, relationship, declarative_base
import fakeredis
import uuid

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
    # Monkey-patch the models in services to use test models
    import app.services.api_key_manager
    import app.services.tier_config_manager
    
    monkeypatch.setattr(app.services.api_key_manager, 'User', TestUser)
    monkeypatch.setattr(app.services.api_key_manager, 'Tier', TestTier)
    monkeypatch.setattr(app.services.api_key_manager, 'APIKey', TestAPIKey)
    
    monkeypatch.setattr(app.services.tier_config_manager, 'Tier', TestTier)
    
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
    
    # Mock the get_redis function in all services
    import app.services.api_key_manager
    import app.services.tier_config_manager
    import app.services.rate_limiter
    
    monkeypatch.setattr(app.services.api_key_manager, 'get_redis', lambda: fake_redis)
    monkeypatch.setattr(app.services.tier_config_manager, 'get_redis', lambda: fake_redis)
    monkeypatch.setattr(app.services.rate_limiter, 'get_redis', lambda: fake_redis)
    
    return fake_redis


class TestAlertConfig(TestBase):
    """Test alert config model."""
    __tablename__ = 'alert_configs'
    
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey('users.id'), nullable=False)
    channel_type = Column(String(20), nullable=False)
    channel_config = Column(JSON, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    user = relationship('TestUser', foreign_keys=[user_id])

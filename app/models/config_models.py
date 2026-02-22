"""SQLAlchemy models for configuration database (PostgreSQL)."""
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, BigInteger, Boolean, DateTime, 
    ForeignKey, CheckConstraint, Index, Date, Text
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid

from app.database import Base


class User(Base):
    """User model for API consumers."""
    __tablename__ = 'users'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    api_keys = relationship('APIKey', back_populates='user', cascade='all, delete-orphan')
    subscriptions = relationship('Subscription', back_populates='user', cascade='all, delete-orphan')
    alert_configs = relationship('AlertConfig', back_populates='user', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<User {self.email}>'


class Tier(Base):
    """Tier model for rate limit configurations."""
    __tablename__ = 'tiers'
    
    id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    
    # Rate limits for different time windows
    limit_per_second = Column(Integer, nullable=True)
    limit_per_minute = Column(Integer, nullable=True)
    limit_per_hour = Column(Integer, nullable=True)
    limit_per_day = Column(Integer, nullable=True)
    
    # Quota configuration
    quota_per_billing_period = Column(BigInteger, nullable=False)
    billing_period_days = Column(Integer, nullable=False, default=30)
    
    # Pricing
    price_cents = Column(Integer, nullable=False)
    
    # Features as JSON array
    features = Column(JSONB, nullable=False, default=list)
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    api_keys = relationship('APIKey', back_populates='tier')
    subscriptions = relationship('Subscription', back_populates='tier')
    
    # Constraints
    __table_args__ = (
        # Ensure all limits are positive integers
        CheckConstraint('limit_per_second IS NULL OR limit_per_second > 0', name='valid_limit_per_second'),
        CheckConstraint('limit_per_minute IS NULL OR limit_per_minute > 0', name='valid_limit_per_minute'),
        CheckConstraint('limit_per_hour IS NULL OR limit_per_hour > 0', name='valid_limit_per_hour'),
        CheckConstraint('limit_per_day IS NULL OR limit_per_day > 0', name='valid_limit_per_day'),
        
        # Ensure monotonic limits (each window limit <= next larger window limit)
        CheckConstraint(
            'limit_per_second IS NULL OR limit_per_minute IS NULL OR limit_per_second <= limit_per_minute',
            name='monotonic_second_minute'
        ),
        CheckConstraint(
            'limit_per_minute IS NULL OR limit_per_hour IS NULL OR limit_per_minute <= limit_per_hour',
            name='monotonic_minute_hour'
        ),
        CheckConstraint(
            'limit_per_hour IS NULL OR limit_per_day IS NULL OR limit_per_hour <= limit_per_day',
            name='monotonic_hour_day'
        ),
        
        # Ensure quota and billing period are positive
        CheckConstraint('quota_per_billing_period > 0', name='valid_quota'),
        CheckConstraint('billing_period_days > 0', name='valid_billing_period'),
        CheckConstraint('price_cents >= 0', name='valid_price'),
    )
    
    def __repr__(self):
        return f'<Tier {self.name}>'


class APIKey(Base):
    """API Key model for authentication and tracking."""
    __tablename__ = 'api_keys'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    tier_id = Column(String(50), ForeignKey('tiers.id'), nullable=False)
    
    # Security: Store only hashed key with salt
    key_hash = Column(String(64), unique=True, nullable=False, index=True)
    salt = Column(String(32), nullable=False)
    
    # Status
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    revoked_at = Column(DateTime, nullable=True)
    
    # Relationships
    user = relationship('User', back_populates='api_keys')
    tier = relationship('Tier', back_populates='api_keys')
    
    # Indexes
    __table_args__ = (
        Index('idx_user_id', 'user_id'),
        Index('idx_active_keys', 'is_active', postgresql_where=(Column('is_active') == True)),
    )
    
    def __repr__(self):
        return f'<APIKey {self.id} user={self.user_id} tier={self.tier_id}>'


class Subscription(Base):
    """Subscription model for user tier management."""
    __tablename__ = 'subscriptions'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    tier_id = Column(String(50), ForeignKey('tiers.id'), nullable=False)
    
    # Billing period
    billing_period_start = Column(Date, nullable=False)
    billing_period_end = Column(Date, nullable=False)
    
    # Status
    status = Column(String(20), nullable=False, default='active')
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    user = relationship('User', back_populates='subscriptions')
    tier = relationship('Tier', back_populates='subscriptions')
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'cancelled', 'expired')",
            name='valid_status'
        ),
        Index('idx_user_active_subscription', 'user_id', 'status', 
              postgresql_where=(Column('status') == 'active')),
    )
    
    def __repr__(self):
        return f'<Subscription user={self.user_id} tier={self.tier_id} status={self.status}>'


class AlertConfig(Base):
    """Alert configuration model for notification channels."""
    __tablename__ = 'alert_configs'
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    
    # Channel configuration
    channel_type = Column(String(20), nullable=False)
    channel_config = Column(JSONB, nullable=False)
    
    # Status
    enabled = Column(Boolean, nullable=False, default=True)
    
    # Timestamps
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    
    # Relationships
    user = relationship('User', back_populates='alert_configs')
    
    # Constraints
    __table_args__ = (
        CheckConstraint(
            "channel_type IN ('email', 'webhook', 'dashboard')",
            name='valid_channel_type'
        ),
        Index('idx_user_enabled_alerts', 'user_id', 'enabled',
              postgresql_where=(Column('enabled') == True)),
    )
    
    def __repr__(self):
        return f'<AlertConfig user={self.user_id} type={self.channel_type}>'

"""SQLAlchemy models for metrics database (TimescaleDB)."""
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, BigInteger, DateTime, Float, Index
)
from sqlalchemy.dialects.postgresql import UUID
from app.database import Base


class UsageEvent(Base):
    """Usage event model for raw API request data."""
    __tablename__ = 'usage_events'
    
    # Time-series primary dimension
    timestamp = Column(DateTime, nullable=False, primary_key=True)
    
    # Identifiers
    api_key_id = Column(UUID(as_uuid=True), nullable=False, primary_key=True)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    tier_id = Column(String(50), nullable=False)
    
    # Request details
    endpoint = Column(String(500), nullable=False)
    method = Column(String(10), nullable=False)
    status_code = Column(Integer, nullable=False)
    
    # Performance metrics
    response_time_ms = Column(Integer, nullable=False)
    request_size = Column(Integer, nullable=False)
    response_size = Column(Integer, nullable=False)
    
    # Indexes for common query patterns
    __table_args__ = (
        Index('idx_usage_api_key_time', 'api_key_id', 'timestamp'),
        Index('idx_usage_user_time', 'user_id', 'timestamp'),
        Index('idx_usage_endpoint', 'endpoint'),
    )
    
    def __repr__(self):
        return f'<UsageEvent {self.api_key_id} {self.endpoint} at {self.timestamp}>'


class UsageMetricsMinute(Base):
    """Aggregated usage metrics at 1-minute granularity."""
    __tablename__ = 'usage_metrics_minute'
    
    # Time bucket (1-minute intervals)
    time_bucket = Column(DateTime, nullable=False, primary_key=True)
    
    # Identifiers
    api_key_id = Column(UUID(as_uuid=True), nullable=False, primary_key=True)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    tier_id = Column(String(50), nullable=False)
    
    # Request counts
    total_requests = Column(Integer, nullable=False)
    successful_requests = Column(Integer, nullable=False)
    failed_requests = Column(Integer, nullable=False)
    rate_limited_requests = Column(Integer, nullable=False)
    
    # Response time metrics
    avg_response_time_ms = Column(Float, nullable=False)
    p50_response_time_ms = Column(Integer, nullable=False)
    p95_response_time_ms = Column(Integer, nullable=False)
    p99_response_time_ms = Column(Integer, nullable=False)
    
    # Data transfer metrics
    total_request_bytes = Column(BigInteger, nullable=False)
    total_response_bytes = Column(BigInteger, nullable=False)
    
    # Indexes
    __table_args__ = (
        Index('idx_metrics_api_key_time', 'api_key_id', 'time_bucket'),
        Index('idx_metrics_user_time', 'user_id', 'time_bucket'),
    )
    
    def __repr__(self):
        return f'<UsageMetricsMinute {self.api_key_id} at {self.time_bucket}>'


class EndpointMetrics(Base):
    """Endpoint-level aggregated metrics."""
    __tablename__ = 'endpoint_metrics'
    
    # Time bucket (1-minute intervals)
    time_bucket = Column(DateTime, nullable=False, primary_key=True)
    
    # Identifiers
    api_key_id = Column(UUID(as_uuid=True), nullable=False, primary_key=True)
    endpoint = Column(String(500), nullable=False, primary_key=True)
    
    # Metrics
    request_count = Column(Integer, nullable=False)
    success_count = Column(Integer, nullable=False)
    avg_response_time_ms = Column(Float, nullable=False)
    
    # Indexes
    __table_args__ = (
        Index('idx_endpoint_metrics_api_key_time', 'api_key_id', 'time_bucket'),
        Index('idx_endpoint_metrics_endpoint', 'endpoint'),
    )
    
    def __repr__(self):
        return f'<EndpointMetrics {self.endpoint} at {self.time_bucket}>'

# Database Models

This directory contains SQLAlchemy ORM models for the API Rate Limiter system.

## Configuration Models (PostgreSQL)

Located in `config_models.py`:

### User
- Represents API consumers
- Fields: id, email, created_at, updated_at
- Relationships: api_keys, subscriptions, alert_configs

### Tier
- Defines rate limit configurations and pricing tiers
- Fields: id, name, limit_per_second, limit_per_minute, limit_per_hour, limit_per_day, quota_per_billing_period, billing_period_days, price_cents, features
- Constraints:
  - All limits must be positive integers
  - Limits must be monotonic (second ≤ minute ≤ hour ≤ day)
  - Quota and billing period must be positive
- Relationships: api_keys, subscriptions

### APIKey
- Authentication tokens for API access
- Fields: id, user_id, tier_id, key_hash, salt, is_active, created_at, revoked_at
- Security: Stores only SHA-256 hashed keys with salt
- Indexes: key_hash (unique), user_id, is_active
- Relationships: user, tier

### Subscription
- User tier subscriptions and billing periods
- Fields: id, user_id, tier_id, billing_period_start, billing_period_end, status, created_at, updated_at
- Status values: 'active', 'cancelled', 'expired'
- Indexes: user_id + status (for active subscriptions)
- Relationships: user, tier

### AlertConfig
- User notification channel configurations
- Fields: id, user_id, channel_type, channel_config, enabled, created_at
- Channel types: 'email', 'webhook', 'dashboard'
- Indexes: user_id + enabled (for active alerts)
- Relationships: user

## Metrics Models (TimescaleDB)

Located in `metrics_models.py`:

### UsageEvent
- Raw API request events (time-series data)
- Fields: timestamp, api_key_id, user_id, tier_id, endpoint, method, status_code, response_time_ms, request_size, response_size
- Hypertable: Partitioned by timestamp (1-day chunks)
- Retention: 90 days
- Indexes: api_key_id + timestamp, user_id + timestamp, endpoint

### UsageMetricsMinute
- Aggregated metrics at 1-minute granularity
- Fields: time_bucket, api_key_id, user_id, tier_id, total_requests, successful_requests, failed_requests, rate_limited_requests, avg_response_time_ms, p50/p95/p99_response_time_ms, total_request_bytes, total_response_bytes
- Hypertable: Partitioned by time_bucket (7-day chunks)
- Retention: 1 year
- Indexes: api_key_id + time_bucket, user_id + time_bucket

### EndpointMetrics
- Endpoint-level aggregated metrics
- Fields: time_bucket, api_key_id, endpoint, request_count, success_count, avg_response_time_ms
- Hypertable: Partitioned by time_bucket (7-day chunks)
- Retention: 1 year
- Indexes: api_key_id + time_bucket, endpoint

## Usage

```python
from app.models import User, Tier, APIKey, UsageEvent
from app.database import get_config_session, get_metrics_session

# Configuration database operations
config_session = get_config_session()
user = User(email='user@example.com')
config_session.add(user)
config_session.commit()

# Metrics database operations
metrics_session = get_metrics_session()
event = UsageEvent(
    timestamp=datetime.utcnow(),
    api_key_id=api_key.id,
    user_id=user.id,
    tier_id=tier.id,
    endpoint='/api/resource',
    method='GET',
    status_code=200,
    response_time_ms=45,
    request_size=256,
    response_size=1024
)
metrics_session.add(event)
metrics_session.commit()
```

## Constraints and Validation

### Tier Constraints
- Positive limits: All rate limits must be > 0
- Monotonic limits: limit_per_second ≤ limit_per_minute ≤ limit_per_hour ≤ limit_per_day
- Positive quota: quota_per_billing_period > 0
- Positive billing period: billing_period_days > 0
- Non-negative price: price_cents ≥ 0

### Subscription Constraints
- Valid status: Must be 'active', 'cancelled', or 'expired'

### AlertConfig Constraints
- Valid channel type: Must be 'email', 'webhook', or 'dashboard'

## Indexes

### Configuration Database
- api_keys.key_hash (unique, for fast key lookup)
- api_keys.user_id (for listing user's keys)
- api_keys.is_active (partial index for active keys only)
- subscriptions.user_id + status (partial index for active subscriptions)
- alert_configs.user_id + enabled (partial index for enabled alerts)

### Metrics Database
- usage_events: api_key_id + timestamp, user_id + timestamp, endpoint
- usage_metrics_minute: api_key_id + time_bucket, user_id + time_bucket
- endpoint_metrics: api_key_id + time_bucket, endpoint

## TimescaleDB Features

All metrics tables are configured as hypertables with:
- Automatic time-based partitioning (chunks)
- Optimized time-series queries
- Automatic data retention policies
- Compression (can be enabled for older chunks)

# Design Document: API Rate Limiter & Usage Analytics Dashboard

## Overview

The API Rate Limiter & Usage Analytics Dashboard is a comprehensive system for tracking, limiting, and analyzing API usage across tiered pricing models. The system consists of three primary subsystems:

1. **Rate Limiting Engine**: High-performance request validation and enforcement
2. **Usage Analytics Pipeline**: Real-time data collection, aggregation, and storage
3. **Dashboard & Alerting**: User-facing analytics and proactive notifications

The design prioritizes low-latency rate limit checks (<10ms p99), accurate usage tracking, and horizontal scalability to support high-volume API traffic.

## Architecture

### System Components

```mermaid
graph TB
    Client[API Client] -->|Request + API Key| Gateway[API Gateway]
    Gateway -->|Validate & Check Limits| RateLimiter[Rate Limiter]
    RateLimiter -->|Query State| StateStore[(Distributed State Store)]
    RateLimiter -->|Allow/Deny| Gateway
    Gateway -->|Record Usage| UsageTracker[Usage Tracker]
    UsageTracker -->|Write Events| EventQueue[Event Queue]
    EventQueue -->|Consume| Aggregator[Usage Aggregator]
    Aggregator -->|Store Metrics| MetricsDB[(Metrics Database)]
    Aggregator -->|Check Thresholds| AlertEngine[Alert Engine]
    AlertEngine -->|Send Notifications| NotificationService[Notification Service]
    Dashboard[Analytics Dashboard] -->|Query Metrics| MetricsDB
    Dashboard -->|Query Config| ConfigDB[(Configuration DB)]
    Admin[Admin Panel] -->|Manage Tiers| ConfigDB
```

### Data Flow

1. **Request Path** (Hot Path - Low Latency):
   - Client sends request with API key
   - API Gateway extracts and validates API key
   - Rate Limiter checks current usage against limits
   - If allowed: request proceeds, usage recorded asynchronously
   - If denied: 429 response returned immediately

2. **Analytics Path** (Warm Path - Near Real-Time):
   - Usage events written to event queue
   - Aggregator consumes events in batches
   - Metrics computed and stored in time-series database
   - Dashboard queries pre-aggregated metrics

3. **Alert Path** (Warm Path):
   - Aggregator evaluates alert thresholds during processing
   - Alert Engine deduplicates and routes notifications
   - Notifications delivered via configured channels

### Technology Choices

- **State Store**: Redis (in-memory, sub-millisecond latency, atomic operations)
- **Event Queue**: Kafka or Redis Streams (high throughput, durability)
- **Metrics Database**: TimescaleDB or ClickHouse (time-series optimized, fast aggregations)
- **Configuration Database**: PostgreSQL (ACID compliance, relational integrity)

## Components and Interfaces

### 1. API Key Manager

**Responsibilities**:
- Generate cryptographically secure API keys
- Store key metadata (user, tier, creation date)
- Handle key lifecycle (create, revoke, list)

**Interface**:
```typescript
interface APIKeyManager {
  generateKey(userId: string, tierId: string): Promise<APIKey>
  revokeKey(keyId: string): Promise<void>
  getKey(keyId: string): Promise<APIKey | null>
  listKeys(userId: string): Promise<APIKey[]>
  validateKey(keyValue: string): Promise<APIKey | null>
}

interface APIKey {
  id: string
  userId: string
  tierId: string
  keyHash: string  // SHA-256 hash of actual key
  createdAt: Date
  revokedAt: Date | null
  isActive: boolean
}
```

**Implementation Notes**:
- Generate keys using cryptographically secure random bytes (32 bytes, base64-encoded)
- Store only hashed versions (SHA-256 with salt)
- Index by keyHash for O(1) lookups
- Cache active keys in memory with TTL for performance

### 2. Rate Limiter

**Responsibilities**:
- Check request against all applicable rate limits
- Increment usage counters atomically
- Return limit status and remaining quota
- Enforce limits with minimal latency

**Interface**:
```typescript
interface RateLimiter {
  checkLimit(apiKey: APIKey, timestamp: Date): Promise<RateLimitResult>
  getCurrentUsage(apiKey: APIKey): Promise<UsageSnapshot>
}

interface RateLimitResult {
  allowed: boolean
  limits: RateLimitInfo[]
  retryAfter?: number  // seconds until next available slot
}

interface RateLimitInfo {
  window: TimeWindow
  limit: number
  remaining: number
  resetAt: Date
}

enum TimeWindow {
  SECOND = 'second',
  MINUTE = 'minute',
  HOUR = 'hour',
  DAY = 'day',
  BILLING_PERIOD = 'billing_period'
}

interface UsageSnapshot {
  perSecond: number
  perMinute: number
  perHour: number
  perDay: number
  billingPeriod: number
}
```

**Algorithm**: Sliding Window Counter

For each time window:
1. Generate key: `ratelimit:{apiKeyId}:{window}:{windowStart}`
2. Atomically increment counter in Redis
3. Set expiration to window duration + grace period
4. Compare counter to limit
5. If any limit exceeded, deny request

**Optimization**: Use Redis pipelining to check all windows in single round-trip

### 3. Tier Configuration Manager

**Responsibilities**:
- Store and retrieve tier configurations
- Validate tier settings
- Handle tier updates and propagation

**Interface**:
```typescript
interface TierConfigManager {
  getTier(tierId: string): Promise<Tier>
  updateTier(tierId: string, config: TierConfig): Promise<void>
  listTiers(): Promise<Tier[]>
}

interface Tier {
  id: string
  name: string
  config: TierConfig
  updatedAt: Date
}

interface TierConfig {
  limits: {
    perSecond?: number
    perMinute?: number
    perHour?: number
    perDay?: number
  }
  quotaPerBillingPeriod: number
  billingPeriodDays: number
  features: string[]
}
```

**Implementation Notes**:
- Cache tier configurations in memory with 60-second TTL
- Publish tier updates to Redis pub/sub for cache invalidation
- Validate that limits are monotonically increasing (perSecond ≤ perMinute ≤ perHour ≤ perDay)

### 4. Usage Tracker

**Responsibilities**:
- Record individual API requests
- Emit usage events to event queue
- Provide non-blocking, fire-and-forget recording

**Interface**:
```typescript
interface UsageTracker {
  recordRequest(event: UsageEvent): void  // Non-blocking
  flush(): Promise<void>  // For graceful shutdown
}

interface UsageEvent {
  timestamp: Date
  apiKeyId: string
  userId: string
  tierId: string
  endpoint: string
  method: string
  statusCode: number
  responseTimeMs: number
  requestSize: number
  responseSize: number
}
```

**Implementation Notes**:
- Buffer events in memory (batch size: 100 events or 1 second)
- Write batches to event queue asynchronously
- Use circuit breaker pattern if queue is unavailable
- Log dropped events for monitoring

### 5. Usage Aggregator

**Responsibilities**:
- Consume usage events from queue
- Compute aggregated metrics
- Store metrics in time-series database
- Evaluate alert thresholds

**Interface**:
```typescript
interface UsageAggregator {
  start(): Promise<void>
  stop(): Promise<void>
  processEvents(events: UsageEvent[]): Promise<void>
}

interface AggregatedMetrics {
  apiKeyId: string
  userId: string
  tierId: string
  timeWindow: Date  // Start of aggregation window
  granularity: 'minute' | 'hour' | 'day'
  
  totalRequests: number
  successfulRequests: number
  failedRequests: number
  rateLimitedRequests: number
  
  avgResponseTimeMs: number
  p50ResponseTimeMs: number
  p95ResponseTimeMs: number
  p99ResponseTimeMs: number
  
  totalRequestBytes: number
  totalResponseBytes: number
  
  endpointBreakdown: Map<string, EndpointMetrics>
}

interface EndpointMetrics {
  endpoint: string
  requestCount: number
  successRate: number
  avgResponseTimeMs: number
}
```

**Implementation Notes**:
- Process events in micro-batches (100-1000 events)
- Compute metrics using streaming algorithms (HyperLogLog for cardinality, t-digest for percentiles)
- Write metrics with 1-minute granularity for real-time dashboard
- Downsample to hourly and daily for historical analysis

### 6. Alert Engine

**Responsibilities**:
- Evaluate alert conditions
- Deduplicate alerts
- Route notifications to appropriate channels

**Interface**:
```typescript
interface AlertEngine {
  evaluateThresholds(metrics: AggregatedMetrics, limits: TierConfig): Promise<Alert[]>
  sendAlert(alert: Alert): Promise<void>
}

interface Alert {
  id: string
  apiKeyId: string
  userId: string
  severity: 'warning' | 'critical' | 'info'
  type: 'approaching_limit' | 'limit_exceeded' | 'quota_warning'
  message: string
  threshold: number
  currentValue: number
  timestamp: Date
}

interface AlertChannel {
  type: 'email' | 'webhook' | 'dashboard'
  config: Record<string, any>
}
```

**Implementation Notes**:
- Maintain alert state in Redis with 5-minute TTL for deduplication
- Use exponential backoff for webhook retries
- Batch email alerts (max 1 per user per 5 minutes)

### 7. Analytics Dashboard API

**Responsibilities**:
- Serve aggregated metrics to frontend
- Provide filtering and time-range queries
- Calculate derived metrics (quota consumption, projections)

**Interface**:
```typescript
interface AnalyticsDashboardAPI {
  getCurrentUsage(apiKeyId: string): Promise<CurrentUsageResponse>
  getUsageTrends(apiKeyId: string, timeRange: TimeRange): Promise<UsageTrends>
  getEndpointBreakdown(apiKeyId: string, timeRange: TimeRange): Promise<EndpointStats[]>
  getQuotaStatus(apiKeyId: string): Promise<QuotaStatus>
}

interface CurrentUsageResponse {
  limits: RateLimitInfo[]
  quotaUsed: number
  quotaLimit: number
  quotaPercentage: number
}

interface UsageTrends {
  dataPoints: DataPoint[]
  granularity: 'minute' | 'hour' | 'day'
}

interface DataPoint {
  timestamp: Date
  requestCount: number
  successRate: number
  avgResponseTime: number
}

interface QuotaStatus {
  used: number
  limit: number
  percentage: number
  estimatedExhaustionDate: Date | null
  billingPeriodEnd: Date
}
```

## Data Models

### Configuration Database Schema (PostgreSQL)

```sql
-- Users table
CREATE TABLE users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email VARCHAR(255) UNIQUE NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Tiers table
CREATE TABLE tiers (
  id VARCHAR(50) PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  limit_per_second INTEGER,
  limit_per_minute INTEGER,
  limit_per_hour INTEGER,
  limit_per_day INTEGER,
  quota_per_billing_period BIGINT NOT NULL,
  billing_period_days INTEGER NOT NULL DEFAULT 30,
  price_cents INTEGER NOT NULL,
  features JSONB NOT NULL DEFAULT '[]',
  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
  
  CONSTRAINT valid_limits CHECK (
    limit_per_second IS NULL OR limit_per_second > 0
  ),
  CONSTRAINT monotonic_limits CHECK (
    (limit_per_second IS NULL OR limit_per_minute IS NULL OR limit_per_second <= limit_per_minute) AND
    (limit_per_minute IS NULL OR limit_per_hour IS NULL OR limit_per_minute <= limit_per_hour) AND
    (limit_per_hour IS NULL OR limit_per_day IS NULL OR limit_per_hour <= limit_per_day)
  )
);

-- API Keys table
CREATE TABLE api_keys (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tier_id VARCHAR(50) NOT NULL REFERENCES tiers(id),
  key_hash VARCHAR(64) NOT NULL UNIQUE,  -- SHA-256 hash
  salt VARCHAR(32) NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  revoked_at TIMESTAMP,
  
  INDEX idx_key_hash (key_hash),
  INDEX idx_user_id (user_id),
  INDEX idx_active (is_active) WHERE is_active = TRUE
);

-- User subscriptions (for tier management)
CREATE TABLE subscriptions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  tier_id VARCHAR(50) NOT NULL REFERENCES tiers(id),
  billing_period_start DATE NOT NULL,
  billing_period_end DATE NOT NULL,
  status VARCHAR(20) NOT NULL CHECK (status IN ('active', 'cancelled', 'expired')),
  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
  
  INDEX idx_user_active (user_id, status) WHERE status = 'active'
);

-- Alert configurations
CREATE TABLE alert_configs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel_type VARCHAR(20) NOT NULL CHECK (channel_type IN ('email', 'webhook', 'dashboard')),
  channel_config JSONB NOT NULL,
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  
  INDEX idx_user_enabled (user_id, enabled) WHERE enabled = TRUE
);
```

### State Store Schema (Redis)

```
# Rate limit counters (sliding window)
ratelimit:{apiKeyId}:second:{windowStart}  -> counter (TTL: 2 seconds)
ratelimit:{apiKeyId}:minute:{windowStart}  -> counter (TTL: 120 seconds)
ratelimit:{apiKeyId}:hour:{windowStart}    -> counter (TTL: 7200 seconds)
ratelimit:{apiKeyId}:day:{windowStart}     -> counter (TTL: 172800 seconds)
ratelimit:{apiKeyId}:billing:{periodStart} -> counter (TTL: 90 days)

# API key cache
apikey:hash:{keyHash} -> JSON(APIKey) (TTL: 300 seconds)

# Tier configuration cache
tier:config:{tierId} -> JSON(TierConfig) (TTL: 60 seconds)

# Alert deduplication
alert:sent:{alertType}:{apiKeyId} -> timestamp (TTL: 300 seconds)
```

### Metrics Database Schema (TimescaleDB)

```sql
-- Usage events (raw data, retained for 90 days)
CREATE TABLE usage_events (
  timestamp TIMESTAMPTZ NOT NULL,
  api_key_id UUID NOT NULL,
  user_id UUID NOT NULL,
  tier_id VARCHAR(50) NOT NULL,
  endpoint VARCHAR(500) NOT NULL,
  method VARCHAR(10) NOT NULL,
  status_code INTEGER NOT NULL,
  response_time_ms INTEGER NOT NULL,
  request_size INTEGER NOT NULL,
  response_size INTEGER NOT NULL
);

SELECT create_hypertable('usage_events', 'timestamp');
CREATE INDEX idx_usage_api_key_time ON usage_events (api_key_id, timestamp DESC);
CREATE INDEX idx_usage_user_time ON usage_events (user_id, timestamp DESC);

-- Aggregated metrics (1-minute granularity)
CREATE TABLE usage_metrics_minute (
  time_bucket TIMESTAMPTZ NOT NULL,
  api_key_id UUID NOT NULL,
  user_id UUID NOT NULL,
  tier_id VARCHAR(50) NOT NULL,
  
  total_requests INTEGER NOT NULL,
  successful_requests INTEGER NOT NULL,
  failed_requests INTEGER NOT NULL,
  rate_limited_requests INTEGER NOT NULL,
  
  avg_response_time_ms DOUBLE PRECISION NOT NULL,
  p50_response_time_ms INTEGER NOT NULL,
  p95_response_time_ms INTEGER NOT NULL,
  p99_response_time_ms INTEGER NOT NULL,
  
  total_request_bytes BIGINT NOT NULL,
  total_response_bytes BIGINT NOT NULL,
  
  PRIMARY KEY (time_bucket, api_key_id)
);

SELECT create_hypertable('usage_metrics_minute', 'time_bucket');

-- Endpoint-level metrics
CREATE TABLE endpoint_metrics (
  time_bucket TIMESTAMPTZ NOT NULL,
  api_key_id UUID NOT NULL,
  endpoint VARCHAR(500) NOT NULL,
  
  request_count INTEGER NOT NULL,
  success_count INTEGER NOT NULL,
  avg_response_time_ms DOUBLE PRECISION NOT NULL,
  
  PRIMARY KEY (time_bucket, api_key_id, endpoint)
);

SELECT create_hypertable('endpoint_metrics', 'time_bucket');
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: API Key Generation Uniqueness and Security

*For any* set of API key generation requests, all generated keys must be unique, cryptographically secure (minimum 32 bytes entropy), and stored only as salted hashes with the original key value unrecoverable from storage.

**Validates: Requirements 1.1, 1.5**

### Property 2: API Key Association Integrity

*For any* API key creation with a user ID and tier ID, retrieving that key must return the exact same user and tier associations.

**Validates: Requirements 1.2**

### Property 3: Active Key Listing Completeness

*For any* user with a set of API keys (some active, some revoked), listing their keys must return exactly the active keys with correct metadata, and must not include revoked keys.

**Validates: Requirements 1.3**

### Property 4: Key Revocation Immediate Effect

*For any* API key, after revocation, validation of that key must immediately fail and all subsequent requests using that key must be rejected.

**Validates: Requirements 1.4**

### Property 5: Tier Configuration Round-Trip

*For any* valid tier configuration with multiple time windows and quota settings, storing and then retrieving the configuration must produce an equivalent configuration with all limits preserved.

**Validates: Requirements 2.1, 2.3**

### Property 6: Time Window Independence

*For any* tier with multiple time window limits, incrementing usage in one time window must not affect the counters or enforcement of other time windows, and exceeding one limit must not prevent enforcement of other limits.

**Validates: Requirements 2.4, 3.4**

### Property 7: Configuration Validation Rejects Invalid Inputs

*For any* tier configuration with invalid values (negative limits, zero limits, invalid durations), the system must reject the configuration, while accepting all valid positive integer limits and valid duration values.

**Validates: Requirements 2.5**

### Property 8: Rate Limit Check Evaluates All Windows

*For any* valid API key with a tier that has multiple configured rate limits, checking that key must evaluate usage against all applicable time windows (second, minute, hour, day, billing period).

**Validates: Requirements 3.1**

### Property 9: Rate Limit Exceeded Response

*For any* API request where usage exceeds any configured rate limit, the response must have HTTP status 429, include a Retry-After header with a positive value, and the request must not be processed.

**Validates: Requirements 3.2, 8.4**

### Property 10: Successful Request Counter Increment

*For any* API request that does not exceed rate limits, the usage counter for each applicable time window must increment by exactly 1, and the request must be allowed to proceed.

**Validates: Requirements 3.3**

### Property 11: Time Window Counter Reset

*For any* time window with accumulated usage, after the window expires, the counter for that window must reset to zero and new requests must start counting from zero.

**Validates: Requirements 3.5**

### Property 12: Usage Event Recording Completeness

*For any* processed API request, the recorded usage event must contain all required fields: timestamp, API key ID, endpoint, response status, and response time, with no fields missing or null.

**Validates: Requirements 4.1**

### Property 13: Usage Aggregation Correctness

*For any* set of usage events grouped by API key, endpoint, and time period, the aggregated metrics (total requests, success rate, average response time, error rate) must correctly reflect the sum, average, and ratios of the underlying events.

**Validates: Requirements 4.3, 4.4**

### Property 14: Dashboard Data Completeness

*For any* user with usage data across multiple time windows and endpoints, the analytics dashboard must display current usage for all configured time windows, billing period quota, and endpoint breakdown with request counts and success rates.

**Validates: Requirements 5.1, 5.3**

### Property 15: Dashboard Granularity Support

*For any* time range query, the analytics dashboard must be able to provide usage trends at daily, weekly, and monthly granularity with correct aggregation at each level.

**Validates: Requirements 5.2**

### Property 16: Quota Consumption Calculation

*For any* usage level and quota limit, the displayed quota percentage must equal (usage / limit) × 100, and if usage rate is positive, the estimated exhaustion date must be calculated as current_date + (remaining_quota / usage_rate).

**Validates: Requirements 5.4**

### Property 17: Alert Threshold Detection

*For any* rate limit, when usage reaches 80% of the limit, a warning alert must be generated; when usage reaches 95%, a critical alert must be generated; and when the limit is exceeded, a limit-exceeded alert must be generated with details about which specific limit was hit.

**Validates: Requirements 6.1, 6.2, 6.3**

### Property 18: Alert Channel Delivery

*For any* alert and any configured alert channel (email, webhook, dashboard), the alert must be delivered to that channel with all alert details preserved.

**Validates: Requirements 6.4**

### Property 19: Alert Deduplication

*For any* alert condition that persists, only one alert of that type for that API key must be sent within any 5-minute window, preventing duplicate notifications.

**Validates: Requirements 6.5**

### Property 20: Tier Upgrade Immediate Application

*For any* user tier upgrade, all API keys associated with that user must immediately reflect the new tier's rate limits in subsequent rate limit checks.

**Validates: Requirements 7.1**

### Property 21: Tier Downgrade Delayed Application

*For any* user tier downgrade, the API keys must continue using the old tier's limits until the current billing period ends, then switch to the new tier's limits at the billing period boundary.

**Validates: Requirements 7.2**

### Property 22: Usage History Preservation

*For any* tier change (upgrade or downgrade), all historical usage data must remain intact, accessible, and correctly attributed to the original time periods and tiers.

**Validates: Requirements 7.3**

### Property 23: Quota Recalculation on Tier Change

*For any* tier change, the quota consumption percentage must be recalculated using the formula (current_usage / new_tier_quota) × 100, reflecting the new tier's quota limit.

**Validates: Requirements 7.4**

### Property 24: Negative Quota Prevention

*For any* attempted tier change, if the new tier's quota is less than current usage (resulting in negative remaining quota), the tier change must be rejected with an appropriate error.

**Validates: Requirements 7.5**

### Property 25: Rate Limit Response Headers Completeness

*For any* API request (whether allowed or rate-limited), the response must include X-RateLimit-Limit, X-RateLimit-Remaining, and X-RateLimit-Reset headers for all applicable time windows configured for that key's tier.

**Validates: Requirements 8.1, 8.2, 8.3, 8.5**

### Property 26: State Persistence and Recovery

*For any* rate limit state persisted to storage, after a system restart, the recovered state must match the persisted state with all counters and timestamps accurately restored.

**Validates: Requirements 9.2**

### Property 27: Degraded Mode Fallback

*For any* scenario where persistent storage is unavailable, the system must continue accepting and processing requests using in-memory tracking, with rate limiting still enforced based on in-memory state.

**Validates: Requirements 9.3**

### Property 28: Persistence Operation Logging

*For any* state persistence operation (save or restore), a corresponding log entry must be created with timestamp, operation type, and success/failure status.

**Validates: Requirements 9.4**

### Property 29: Corrupted Data Recovery Handling

*For any* corrupted or invalid data encountered during recovery from storage, the system must detect the corruption, discard the corrupted records, log the issue, and continue recovery with remaining valid data.

**Validates: Requirements 9.5**

## Error Handling

### Error Categories

1. **Authentication Errors**:
   - Invalid API key: Return 401 Unauthorized
   - Revoked API key: Return 401 Unauthorized with specific message
   - Missing API key: Return 401 Unauthorized

2. **Rate Limiting Errors**:
   - Rate limit exceeded: Return 429 Too Many Requests with Retry-After header
   - Include which specific limit was exceeded in response body
   - Provide clear guidance on when to retry

3. **Configuration Errors**:
   - Invalid tier configuration: Reject with 400 Bad Request and validation details
   - Tier not found: Return 404 Not Found
   - Invalid time window: Return 400 Bad Request

4. **System Errors**:
   - State store unavailable: Fall back to in-memory mode, log error
   - Metrics database unavailable: Buffer events, retry with exponential backoff
   - Event queue full: Apply backpressure, log dropped events

5. **Data Errors**:
   - Corrupted state data: Discard, log, continue with fresh state
   - Invalid usage event: Log and skip, don't block processing
   - Aggregation failure: Log error, retry with smaller batch

### Error Response Format

```json
{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Rate limit exceeded for time window: per_minute",
    "details": {
      "limit": 1000,
      "window": "minute",
      "retryAfter": 45
    }
  }
}
```

### Retry Strategy

- **Rate limit errors**: Client should respect Retry-After header
- **Transient system errors**: Exponential backoff (1s, 2s, 4s, 8s, 16s max)
- **Authentication errors**: Do not retry without fixing credentials
- **Configuration errors**: Do not retry without fixing configuration

### Circuit Breaker Pattern

Apply circuit breakers to external dependencies:
- **State Store**: Open after 5 consecutive failures, half-open after 30s
- **Metrics Database**: Open after 10 consecutive failures, half-open after 60s
- **Event Queue**: Open after 20 consecutive failures, half-open after 30s

When circuit is open:
- State Store: Use in-memory fallback
- Metrics Database: Buffer events in memory (max 10,000 events)
- Event Queue: Log dropped events, increment dropped counter

## Testing Strategy

### Dual Testing Approach

This feature requires both unit tests and property-based tests for comprehensive coverage:

- **Unit tests**: Verify specific examples, edge cases, and error conditions
- **Property tests**: Verify universal properties across all inputs

Both approaches are complementary and necessary. Unit tests catch concrete bugs and validate specific scenarios, while property tests verify general correctness across a wide range of inputs.

### Property-Based Testing

**Framework**: Use `fast-check` (TypeScript/JavaScript) or `hypothesis` (Python) for property-based testing.

**Configuration**:
- Minimum 100 iterations per property test (due to randomization)
- Each property test must reference its design document property
- Tag format: `Feature: api-rate-limiter, Property {number}: {property_text}`

**Property Test Examples**:

```typescript
// Example: Property 1 - API Key Generation Uniqueness
test('Feature: api-rate-limiter, Property 1: API Key Generation Uniqueness and Security', async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 10, max: 100 }), // number of keys to generate
      async (numKeys) => {
        const keys = [];
        for (let i = 0; i < numKeys; i++) {
          const key = await apiKeyManager.generateKey(`user-${i}`, 'free');
          keys.push(key);
        }
        
        // All keys must be unique
        const uniqueKeys = new Set(keys.map(k => k.keyHash));
        expect(uniqueKeys.size).toBe(numKeys);
        
        // All keys must have sufficient entropy (32+ bytes)
        keys.forEach(key => {
          expect(key.keyHash.length).toBeGreaterThanOrEqual(64); // SHA-256 = 64 hex chars
        });
        
        // Original key value must not be stored
        const storedKey = await storage.getKey(keys[0].id);
        expect(storedKey.keyValue).toBeUndefined();
      }
    ),
    { numRuns: 100 }
  );
});

// Example: Property 10 - Successful Request Counter Increment
test('Feature: api-rate-limiter, Property 10: Successful Request Counter Increment', async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.record({
        apiKey: fc.string(),
        initialCount: fc.integer({ min: 0, max: 100 }),
        requestCount: fc.integer({ min: 1, max: 50 })
      }),
      async ({ apiKey, initialCount, requestCount }) => {
        // Setup: Set initial counter
        await rateLimiter.setCounter(apiKey, 'minute', initialCount);
        
        // Execute: Make requests under the limit
        for (let i = 0; i < requestCount; i++) {
          const result = await rateLimiter.checkLimit(apiKey, new Date());
          expect(result.allowed).toBe(true);
        }
        
        // Verify: Counter incremented by exact request count
        const finalCount = await rateLimiter.getCounter(apiKey, 'minute');
        expect(finalCount).toBe(initialCount + requestCount);
      }
    ),
    { numRuns: 100 }
  );
});
```

### Unit Testing

**Focus Areas**:
- Specific edge cases (e.g., exactly at rate limit boundary)
- Error conditions (e.g., invalid API key, storage failure)
- Integration points between components
- Time-based behavior (e.g., window expiration)

**Unit Test Examples**:

```typescript
describe('Rate Limiter Edge Cases', () => {
  test('Request exactly at limit boundary is allowed', async () => {
    const apiKey = await createTestKey('free'); // limit: 100/minute
    
    // Make 99 requests
    for (let i = 0; i < 99; i++) {
      await rateLimiter.checkLimit(apiKey, new Date());
    }
    
    // 100th request should be allowed
    const result = await rateLimiter.checkLimit(apiKey, new Date());
    expect(result.allowed).toBe(true);
    expect(result.limits[0].remaining).toBe(0);
  });
  
  test('Request immediately after limit is denied', async () => {
    const apiKey = await createTestKey('free'); // limit: 100/minute
    
    // Exhaust limit
    for (let i = 0; i < 100; i++) {
      await rateLimiter.checkLimit(apiKey, new Date());
    }
    
    // Next request should be denied
    const result = await rateLimiter.checkLimit(apiKey, new Date());
    expect(result.allowed).toBe(false);
    expect(result.retryAfter).toBeGreaterThan(0);
  });
  
  test('Revoked key returns 401 error', async () => {
    const apiKey = await createTestKey('free');
    await apiKeyManager.revokeKey(apiKey.id);
    
    await expect(
      rateLimiter.checkLimit(apiKey, new Date())
    ).rejects.toThrow('API key has been revoked');
  });
});

describe('Usage Aggregation', () => {
  test('Empty event set produces zero metrics', async () => {
    const metrics = await aggregator.aggregate([]);
    expect(metrics.totalRequests).toBe(0);
    expect(metrics.successfulRequests).toBe(0);
  });
  
  test('Single event aggregates correctly', async () => {
    const event = createTestEvent({ statusCode: 200, responseTimeMs: 150 });
    const metrics = await aggregator.aggregate([event]);
    
    expect(metrics.totalRequests).toBe(1);
    expect(metrics.successfulRequests).toBe(1);
    expect(metrics.avgResponseTimeMs).toBe(150);
  });
});
```

### Integration Testing

**Scenarios**:
1. End-to-end request flow: API key validation → rate limit check → usage recording → metrics aggregation
2. Tier upgrade flow: Change tier → verify new limits applied → verify usage history preserved
3. Alert flow: Exceed threshold → alert generated → notification delivered
4. Recovery flow: Persist state → restart system → verify state restored

### Load Testing

**Performance Targets**:
- Rate limiter: 10,000 requests/second per instance, p99 latency < 10ms
- Usage tracker: 5,000 events/second write throughput
- Analytics dashboard: 1,000 concurrent users, page load < 2s

**Tools**: k6 or Apache JMeter for load generation

### Monitoring and Observability

**Key Metrics**:
- Rate limit check latency (p50, p95, p99)
- Rate limit hit rate (percentage of requests denied)
- Usage event processing lag (time from event to aggregation)
- Alert delivery latency
- System error rates by component

**Dashboards**:
- Operational dashboard: System health, error rates, latency
- Business dashboard: API usage trends, tier distribution, revenue metrics

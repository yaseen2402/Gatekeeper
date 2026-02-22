# Project Walkthrough

This document provides a structured walkthrough of the API Rate Limiter project, covering architecture, implementation decisions, AI usage, and potential extensions.

## Project Overview

This is a production-ready API gateway that provides multi-window rate limiting, usage analytics, and real-time monitoring. The system is designed to handle high-throughput API traffic while maintaining accurate rate limits and collecting detailed usage metrics.

**Duration:** 

## 1. System Architecture 

### High-Level Components

The system consists of four main layers:

1. **API Gateway Layer** - Flask application handling incoming requests
2. **Rate Limiting Layer** - Redis-based counters for multi-window rate limiting
3. **Storage Layer** - PostgreSQL for configuration, TimescaleDB for metrics
4. **Frontend Layer** - React dashboard for visualization

### Data Flow

```
Client Request
    → Middleware (API Key Validation)
    → Rate Limiter (Check Limits)
    → Business Logic
    → Usage Tracker (Record Event)
    → Response
```

### Key Design Decisions

**Why Redis for Rate Limiting?**
- Atomic operations (INCR, EXPIRE) prevent race conditions
- In-memory storage provides sub-millisecond latency
- Native TTL support for automatic window expiration

**Why TimescaleDB for Metrics?**
- Optimized for time-series data with automatic partitioning
- Efficient aggregation queries over large time ranges
- PostgreSQL compatibility for familiar tooling

**Why Buffered Event Processing?**
- Reduces database write load by batching events
- Maintains data integrity with periodic flushes
- Allows system to handle traffic spikes without blocking requests

## 2. Core Implementation 

### Rate Limiting Engine

Located in `app/services/rate_limiter.py`

**Algorithm:** Sliding window counter using Redis

```python
# Pseudo-code
key = f"ratelimit:{api_key}:{window}"
count = redis.incr(key)
if count == 1:
    redis.expire(key, window_duration)
return count <= limit
```

**Multi-Window Support:**
- Per-second: Prevents burst attacks
- Per-minute: Standard API rate limiting
- Per-hour: Protects against sustained abuse
- Per-day: Daily quota enforcement
- Billing period: Monthly usage caps

Each window is checked independently. Request is allowed only if all windows are within limits.

### Usage Tracking

Located in `app/services/usage_tracker.py`

**Architecture:**
- Background thread runs flush worker
- Events buffered in memory queue
- Periodic batch writes to database
- Graceful shutdown ensures no data loss

**Event Data Captured:**
- Timestamp, API key, endpoint, method
- Response time, status code
- Request/response sizes

### API Key Management

Located in `app/services/api_key_manager.py`

**Security Model:**
- Keys generated using `secrets.token_urlsafe(32)`
- SHA-256 hash stored in database
- Original key returned once at creation
- Validation compares hash of provided key

**Key Lifecycle:**
1. Create: Generate random key, hash, store
2. Validate: Hash provided key, compare with stored hash
3. Revoke: Set is_active flag to false

### Analytics Engine

Located in `app/routes/analytics.py`

**Endpoints:**
- Current usage: Real-time counters from Redis
- Quota status: Billing period consumption
- Endpoint breakdown: Aggregated metrics by endpoint
- Trends: Historical usage over time

**Query Optimization:**
- Pre-aggregated metrics in 1-minute buckets
- Indexes on api_key_id and time_bucket
- Limit query ranges to prevent full table scans

## 3. AI Usage in Development 

### Code Generation
- Boilerplate for Flask routes and SQLAlchemy models
- Test case scaffolding
- API client implementation

### Architecture Decisions
- Evaluated trade-offs between different rate limiting algorithms
- Compared storage options for time-series data
- Reviewed security best practices for API key management

### Debugging Assistance
- Identified race conditions in concurrent request handling
- Resolved database connection pooling issues
- Fixed React component re-render loops

### Documentation
- Generated API documentation from code
- Created setup instructions
- Wrote inline code comments

**Human Oversight:**
- All architectural decisions reviewed and validated
- Security implementations manually audited
- Performance characteristics tested under load
- Code refactored for maintainability

## 4. Technical Risks and Mitigations 

### Risk 1: Redis Single Point of Failure

**Impact:** If Redis goes down, rate limiting fails

**Mitigation:**
- Implement Redis Sentinel for automatic failover
- Add circuit breaker to degrade gracefully
- Consider Redis Cluster for horizontal scaling

**Current State:** Single Redis instance (acceptable for development)

### Risk 2: Rate Limit Synchronization

**Impact:** Distributed deployments may have inconsistent rate limits

**Mitigation:**
- Centralized Redis ensures consistency
- Use Redis Cluster with hash slots for scaling
- Consider distributed rate limiting algorithms (e.g., token bucket with gossip protocol)

**Current State:** Centralized Redis works for single-region deployments

### Risk 3: Database Write Bottleneck

**Impact:** High traffic could overwhelm TimescaleDB writes

**Mitigation:**
- Buffered event processing reduces write frequency
- Batch inserts improve throughput
- TimescaleDB compression for older data
- Consider write-optimized storage (e.g., ClickHouse) for extreme scale

**Current State:** Buffering handles moderate traffic well

### Risk 4: API Key Compromise

**Impact:** Stolen keys could be used maliciously

**Mitigation:**
- Implement key rotation mechanism
- Add key expiration dates
- Monitor for unusual usage patterns
- Support IP whitelisting per key

**Current State:** Basic hashing implemented, rotation not automated

### Risk 5: Frontend Polling Overhead

**Impact:** Dashboard polling creates unnecessary load

**Mitigation:**
- Implement WebSocket for real-time updates
- Add server-sent events (SSE) for one-way streaming
- Increase polling intervals
- Cache analytics responses

**Current State:** Polling disabled, manual refresh only

## 5. Extension Opportunities 

### Short-Term Extensions 

**1. API Key Rotation**
- Add expiration dates to keys
- Implement automatic rotation workflow
- Notify users before expiration

**2. Enhanced Alerting**
- Email/SMS notifications for threshold violations
- Webhook support for custom integrations
- Alert history and acknowledgment

**3. Advanced Analytics**
- Cost tracking per API key
- Anomaly detection in usage patterns
- Predictive quota exhaustion

**4. Dashboard Improvements**
- Real-time updates via WebSocket
- Customizable date ranges
- Export data to CSV/JSON


## 6. Flow 

**Step 1: Create API Key**
```bash
curl -X POST http://localhost:5000/api/v1/keys \
  -H "Content-Type: application/json" \
  -d '{"userId": "demo-user", "tierId": "free"}'
```

**Step 2: Make Protected Request**
```bash
curl http://localhost:5000/api/v1/protected/data \
  -H "X-API-Key: <your-key>"
```

**Step 3: View Analytics**
- Open dashboard at http://localhost:3000
- Enter API key
- View current usage, quota status, endpoint breakdown

**Step 4: Test Rate Limiting**
```bash
# Rapid requests to trigger rate limit
for i in {1..100}; do
  curl http://localhost:5000/api/v1/protected/data \
    -H "X-API-Key: <your-key>"
done
```

**Step 5: Observe Rate Limit Response**
- 429 status code returned
- Retry-After header indicates wait time
- Dashboard shows rate limit violations


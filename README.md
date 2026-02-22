# API Rate Limiter & Usage Analytics Dashboard

Production-ready API gateway with multi-window rate limiting, usage analytics, and real-time monitoring. Built with Flask and React.

## Core Features

- Multi-window rate limiting (per second, minute, hour, day, billing period)
- Secure API key management with SHA-256 hashing
- Real-time usage tracking with buffered event processing
- Time-series metrics storage using TimescaleDB
- Alert engine with configurable thresholds
- React dashboard with analytics visualization

## Technical Stack

**Backend:**
- Flask (Python 3.8+) - REST API framework
- Redis 6.0+ - Rate limiting and event buffering
- PostgreSQL 13+ - Configuration storage
- TimescaleDB - Time-series metrics
- SQLAlchemy - ORM
- Pydantic - Request validation

**Frontend:**
- React 18 - UI framework
- Vite - Build tool
- Axios - HTTP client

## Quick Start

### Prerequisites

Ensure the following are installed and running:
- Python 3.8+
- Node.js 18+
- Redis 6.0+
- PostgreSQL 13+ with TimescaleDB extension

### Database Setup

```bash
# Create databases
psql -U postgres
CREATE DATABASE gatekeeper_config;
CREATE DATABASE gatekeeper_metrics;

# Enable TimescaleDB extension
\c gatekeeper_metrics
CREATE EXTENSION IF NOT EXISTS timescaledb;
\q
```

### Backend Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Run migrations
python migrations/run_migrations.py

# Seed default tiers
python seed_database.py

# Start server
python -m app.main
```

Backend runs at http://localhost:5000

### Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Frontend runs at http://localhost:3000

### Create API Key

```bash
curl -X POST http://localhost:5000/api/v1/keys \
  -H "Content-Type: application/json" \
  -d '{"userId": "test-user", "tierId": "free"}'
```

Use the returned key in the dashboard.

## Project Structure

```
├── app/
│   ├── routes/              # API endpoints
│   │   ├── analytics.py     # Usage analytics
│   │   ├── api_keys.py      # Key management
│   │   └── protected.py     # Protected test endpoints
│   ├── services/            # Business logic
│   │   ├── rate_limiter.py  # Rate limiting engine
│   │   ├── usage_tracker.py # Event tracking
│   │   └── alert_engine.py  # Threshold monitoring
│   ├── models/              # Database models
│   │   ├── config_models.py # API keys, tiers
│   │   └── metrics_models.py # Time-series data
│   ├── middleware.py        # Auth, rate limiting
│   └── main.py              # Application factory
├── frontend/
│   └── src/
│       ├── components/      # React components
│       └── api.js           # API client
├── migrations/              # Database migrations
└── tests/                   # Test suite
```

## Key Technical Decisions

### Rate Limiting Strategy
Uses Redis-based sliding window counters for accurate rate limiting across multiple time windows. Each window is tracked independently with atomic increment operations.

### Usage Tracking Architecture
Implements buffered event processing to minimize database writes. Events are batched in memory and flushed periodically to TimescaleDB, reducing I/O overhead while maintaining data integrity.

### API Key Security
API keys are hashed using SHA-256 before storage. Only hashes are stored in the database, preventing key exposure in case of database compromise.

### Time-Series Storage
TimescaleDB provides efficient storage and querying of metrics data. Automatic partitioning by time enables fast queries over large datasets.

### Alert Engine
Runs as a background thread, periodically checking usage against configured thresholds. Alerts are logged and can be extended to send notifications.

## API Endpoints

### Key Management
- `POST /api/v1/keys` - Create new API key
- `GET /api/v1/keys?userId={id}` - List user's keys
- `DELETE /api/v1/keys/{id}` - Revoke key

### Analytics (requires API key)
- `GET /api/analytics/current` - Current usage across all windows
- `GET /api/analytics/quota` - Quota consumption and billing period
- `GET /api/analytics/endpoints?days=7` - Per-endpoint breakdown
- `GET /api/analytics/trends?days=7` - Historical usage trends

### Protected Endpoints (for testing)
- `GET /api/v1/protected/data` - Test endpoint with rate limiting

All protected endpoints require `X-API-Key` header.

## Configuration

Environment variables (`.env`):

```
FLASK_ENV=development
LOG_LEVEL=INFO

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0

# PostgreSQL
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_password
CONFIG_DB_NAME=gatekeeper_config
METRICS_DB_NAME=gatekeeper_metrics
```

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app tests/

# Run specific test file
pytest tests/test_rate_limiter.py
```

## Production Considerations

### Security
- Use HTTPS in production
- Rotate API keys regularly
- Implement key expiration
- Add IP whitelisting for sensitive endpoints
- Enable Redis authentication

### Scalability
- Deploy Redis in cluster mode for high availability
- Use read replicas for PostgreSQL
- Implement connection pooling
- Add caching layer for frequently accessed data
- Consider horizontal scaling with load balancer

### Monitoring
- Set up application logging aggregation
- Monitor Redis memory usage
- Track database query performance
- Set up alerts for rate limit violations
- Monitor API response times

## Known Limitations

- Rate limits reset independently per window (no token bucket)
- Alert engine runs in-process (not distributed)
- No built-in API key rotation mechanism
- Frontend polling for updates (no WebSocket support)
- Single Redis instance (no clustering in default setup)

## Documentation

- [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) - Detailed architecture decisions
- [WALKTHROUGH_GUIDE.md](WALKTHROUGH_GUIDE.md) - Project walkthrough for presentation
- [API_USAGE.md](API_USAGE.md) - Complete API reference
- [QUICKSTART.md](QUICKSTART.md) - 5-minute setup guide

## License

MIT


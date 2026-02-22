# API Rate Limiter & Usage Analytics Dashboard

Production-ready API rate limiting system with real-time analytics. Built with Python Flask backend and React frontend.

## Features

- Multi-window rate limiting (second, minute, hour, day, billing period)
- Cryptographically secure API key management
- Real-time usage tracking and analytics
- Alert engine with threshold detection
- React dashboard with live updates

## Prerequisites

- Python 3.8+
- Node.js 18+
- Redis 6.0+
- PostgreSQL 13+ (with TimescaleDB extension)

## Setup Instructions

### 1. Database Setup

**Install PostgreSQL and TimescaleDB extension:**

```bash
# Create databases
psql -U postgres
CREATE DATABASE gatekeeper_config;
CREATE DATABASE gatekeeper_metrics;

# Enable TimescaleDB extension on metrics database
\c gatekeeper_metrics
CREATE EXTENSION IF NOT EXISTS timescaledb;
\q
```

**Start Redis:**

```bash
# Install Redis: https://redis.io/download
memurai-cli
```

### 2. Backend Setup

```bash
# Install Python dependencies
pip install -r requirements.txt

# Run database migrations
python migrations/run_migrations.py

# Start backend server
python -m app.main
```

Backend runs on **http://localhost:5000**

### 3. Frontend Setup

```bash
# Navigate to frontend directory
cd frontend

# Install dependencies
npm install

# Start development server
npm run dev
```

Frontend runs on **http://localhost:3000**

### 4. Create Your First API Key

```bash
curl -X POST http://localhost:5000/api/keys \
  -H "Content-Type: application/json" \
  -d '{"userId": "demo-user", "tierId": "free"}'
```

Copy the returned API key and enter it in the dashboard at http://localhost:3000

## Project Structure

```
├── app/                    # Backend (Flask)
│   ├── blueprints/         # API routes
│   ├── services/           # Business logic
│   ├── models/             # Database schemas
│   └── middleware.py       # Auth, rate limiting, tracking
├── frontend/               # Frontend (React)
│   └── src/
│       ├── components/     # React components
│       └── api.js          # API client
├── migrations/             # Database migrations
├── tests/                  # Test suite
└── requirements.txt        # Python dependencies
```

## API Endpoints

All protected endpoints require `X-API-Key` header.

**Key Management:**
- `POST /api/keys` - Create API key
- `GET /api/keys?userId={id}` - List keys
- `DELETE /api/keys/{id}` - Revoke key

**Analytics:**
- `GET /api/analytics/current` - Current usage
- `GET /api/analytics/quota` - Quota status
- `GET /api/analytics/endpoints` - Endpoint breakdown
- `GET /api/analytics/trends` - Usage trends

See [API_USAGE.md](API_USAGE.md) for detailed documentation.


## Architecture

- **Rate Limiting:** Redis-based sliding window counters
- **Usage Tracking:** Event buffering with Redis Streams
- **Metrics Storage:** TimescaleDB for time-series data
- **Authentication:** SHA-256 hashed API keys
- **Frontend:** React 

## Documentation

- [API_USAGE.md](API_USAGE.md) - Complete API documentation
- [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) - Architecture details
- [WALKTHROUGH_GUIDE.md](WALKTHROUGH_GUIDE.md) - Presentation guide
- [QUICKSTART.md](QUICKSTART.md) - 5-minute setup guide

## Troubleshooting

**Backend won't start:**
- Check Redis: `redis-cli ping`
- Check PostgreSQL: `psql -l`
- Verify .env configuration

**Frontend won't start:**
- Run `npm install` in frontend directory
- Check Node.js version: `node --version`

**Database errors:**
- Run migrations: `python migrations/run_migrations.py`
- Check database credentials in .env


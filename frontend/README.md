# API Rate Limiter Dashboard - Frontend

A minimal React dashboard for monitoring API usage and rate limits.

## Features

- Real-time usage monitoring across all time windows
- Quota status with exhaustion estimates
- Endpoint breakdown with success rates
- Auto-refresh every 5-15 seconds
- Clean, responsive UI

## Setup

1. Install dependencies:
```bash
npm install
```

2. Start development server:
```bash
npm run dev
```

The frontend will run on http://localhost:3000 and proxy API requests to http://localhost:5000.

## Build for Production

```bash
npm run build
```

The built files will be in the `dist` directory.

## Architecture

### Components

- `App.jsx` - Main application with API key management
- `CurrentUsage.jsx` - Real-time usage across time windows
- `QuotaStatus.jsx` - Billing period quota with progress
- `EndpointBreakdown.jsx` - Usage breakdown by endpoint

### API Client

`api.js` - Axios-based client with:
- Automatic API key header injection
- Error handling
- Type-safe method signatures

### Design Principles

1. **Simplicity** - Minimal dependencies, straightforward code
2. **Separation of Concerns** - Components handle UI, API client handles data
3. **Error Handling** - Graceful degradation with user feedback
4. **Real-time Updates** - Auto-refresh with configurable intervals
5. **Responsive** - Works on desktop and mobile

## API Integration

The frontend expects these backend endpoints:

- `GET /api/analytics/current` - Current usage data
- `GET /api/analytics/quota` - Quota status
- `GET /api/analytics/endpoints?days=7` - Endpoint breakdown
- `GET /api/analytics/trends?granularity=daily&days=7` - Usage trends

All requests include `X-API-Key` header for authentication.

## Configuration

Edit `vite.config.js` to change the backend proxy URL:

```javascript
proxy: {
  '/api': {
    target: 'http://your-backend-url',
    changeOrigin: true
  }
}
```

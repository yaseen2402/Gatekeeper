# Database Migrations

This directory contains database migration scripts for the API Rate Limiter system.

## Migration Files

- `001_create_config_schema.py` - Creates PostgreSQL configuration tables (users, tiers, api_keys, subscriptions, alert_configs)
- `002_create_metrics_schema.py` - Creates TimescaleDB metrics tables with hypertables and retention policies

## Running Migrations

### Run all migrations (upgrade)
```bash
python -m migrations.run_migrations upgrade
```

### Rollback all migrations (downgrade)
```bash
python -m migrations.run_migrations downgrade
```

### Run individual migration
```bash
# Upgrade
python -m migrations.001_create_config_schema

# Downgrade
python -m migrations.001_create_config_schema downgrade
```

## Prerequisites

Before running migrations, ensure:

1. PostgreSQL database is running and accessible
2. TimescaleDB extension is installed on the metrics database
3. Environment variables are configured in `.env`:
   - `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
   - `TIMESCALE_HOST`, `TIMESCALE_PORT`, `TIMESCALE_DB`, `TIMESCALE_USER`, `TIMESCALE_PASSWORD`

## Migration Structure

Each migration file contains:
- `upgrade()` - Creates tables and applies schema changes
- `downgrade()` - Reverts changes (drops tables)
- `main()` - Entry point for running the migration

## TimescaleDB Features

The metrics schema uses TimescaleDB features:
- **Hypertables**: Automatic partitioning for time-series data
- **Retention Policies**: Automatic data cleanup (90 days for raw events, 1 year for aggregated metrics)
- **Chunk Intervals**: Optimized for query performance (1 day for events, 7 days for metrics)

## Adding New Migrations

1. Create a new file: `migrations/00X_description.py`
2. Implement `upgrade()` and `downgrade()` functions
3. Add the module name to `MIGRATION_MODULES` in `run_migrations.py`
4. Test both upgrade and downgrade paths

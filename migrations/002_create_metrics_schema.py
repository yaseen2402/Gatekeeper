"""
Migration: Create TimescaleDB metrics schema.

Creates tables for:
- usage_events (hypertable)
- usage_metrics_minute (hypertable)
- endpoint_metrics (hypertable)

Sets up:
- Hypertables for time-series optimization
- Indexes for common query patterns
- Data retention policies (90 days for raw events)

Run with: python -m migrations.002_create_metrics_schema
"""
from sqlalchemy import text
from app.database import metrics_engine, Base
from app.models.metrics_models import UsageEvent, UsageMetricsMinute, EndpointMetrics
from app.logging_config import get_logger

logger = get_logger(__name__)


def upgrade():
    """Create all metrics tables and configure TimescaleDB."""
    logger.info('Running migration: 002_create_metrics_schema (upgrade)')
    
    try:
        # Create all tables defined in Base metadata
        Base.metadata.create_all(bind=metrics_engine, checkfirst=True)
        
        logger.info('Successfully created metrics schema tables')
        
        # Convert tables to hypertables for time-series optimization
        with metrics_engine.connect() as conn:
            # Enable TimescaleDB extension if not already enabled
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE"))
            conn.commit()
            
            logger.info('TimescaleDB extension enabled')
            
            # Create hypertable for usage_events
            try:
                conn.execute(text("""
                    SELECT create_hypertable(
                        'usage_events',
                        'timestamp',
                        if_not_exists => TRUE,
                        chunk_time_interval => INTERVAL '1 day'
                    )
                """))
                conn.commit()
                logger.info('Created hypertable: usage_events')
            except Exception as e:
                if 'already a hypertable' not in str(e).lower():
                    raise
                logger.info('Hypertable usage_events already exists')
            
            # Create hypertable for usage_metrics_minute
            try:
                conn.execute(text("""
                    SELECT create_hypertable(
                        'usage_metrics_minute',
                        'time_bucket',
                        if_not_exists => TRUE,
                        chunk_time_interval => INTERVAL '7 days'
                    )
                """))
                conn.commit()
                logger.info('Created hypertable: usage_metrics_minute')
            except Exception as e:
                if 'already a hypertable' not in str(e).lower():
                    raise
                logger.info('Hypertable usage_metrics_minute already exists')
            
            # Create hypertable for endpoint_metrics
            try:
                conn.execute(text("""
                    SELECT create_hypertable(
                        'endpoint_metrics',
                        'time_bucket',
                        if_not_exists => TRUE,
                        chunk_time_interval => INTERVAL '7 days'
                    )
                """))
                conn.commit()
                logger.info('Created hypertable: endpoint_metrics')
            except Exception as e:
                if 'already a hypertable' not in str(e).lower():
                    raise
                logger.info('Hypertable endpoint_metrics already exists')
            
            # Set up data retention policy for usage_events (90 days)
            try:
                conn.execute(text("""
                    SELECT add_retention_policy(
                        'usage_events',
                        INTERVAL '90 days',
                        if_not_exists => TRUE
                    )
                """))
                conn.commit()
                logger.info('Set retention policy for usage_events: 90 days')
            except Exception as e:
                if 'already exists' not in str(e).lower():
                    raise
                logger.info('Retention policy for usage_events already exists')
            
            # Set up data retention policy for usage_metrics_minute (1 year)
            try:
                conn.execute(text("""
                    SELECT add_retention_policy(
                        'usage_metrics_minute',
                        INTERVAL '1 year',
                        if_not_exists => TRUE
                    )
                """))
                conn.commit()
                logger.info('Set retention policy for usage_metrics_minute: 1 year')
            except Exception as e:
                if 'already exists' not in str(e).lower():
                    raise
                logger.info('Retention policy for usage_metrics_minute already exists')
            
            # Set up data retention policy for endpoint_metrics (1 year)
            try:
                conn.execute(text("""
                    SELECT add_retention_policy(
                        'endpoint_metrics',
                        INTERVAL '1 year',
                        if_not_exists => TRUE
                    )
                """))
                conn.commit()
                logger.info('Set retention policy for endpoint_metrics: 1 year')
            except Exception as e:
                if 'already exists' not in str(e).lower():
                    raise
                logger.info('Retention policy for endpoint_metrics already exists')
        
        logger.info('Successfully configured TimescaleDB hypertables and retention policies')
        
    except Exception as e:
        logger.error(f'Failed to create metrics schema: {str(e)}')
        raise


def downgrade():
    """Drop all metrics tables."""
    logger.info('Running migration: 002_create_metrics_schema (downgrade)')
    
    try:
        with metrics_engine.connect() as conn:
            # Drop tables (TimescaleDB will handle hypertable cleanup)
            conn.execute(text('DROP TABLE IF EXISTS endpoint_metrics CASCADE'))
            conn.execute(text('DROP TABLE IF EXISTS usage_metrics_minute CASCADE'))
            conn.execute(text('DROP TABLE IF EXISTS usage_events CASCADE'))
            conn.commit()
        
        logger.info('Successfully dropped metrics schema tables')
        
    except Exception as e:
        logger.error(f'Failed to drop metrics schema: {str(e)}')
        raise


def main():
    """Run the migration."""
    import sys
    
    if len(sys.argv) > 1 and sys.argv[1] == 'downgrade':
        downgrade()
    else:
        upgrade()


if __name__ == '__main__':
    # Initialize database connection
    from app.main import create_app
    app = create_app()
    
    with app.app_context():
        main()

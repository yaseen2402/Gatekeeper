"""
Migration: Create PostgreSQL configuration schema.

Creates tables for:
- users
- tiers
- api_keys
- subscriptions
- alert_configs

Run with: python -m migrations.001_create_config_schema
"""
from sqlalchemy import text
from app.database import config_engine, Base
from app.models.config_models import User, Tier, APIKey, Subscription, AlertConfig
from app.logging_config import get_logger

logger = get_logger(__name__)


def upgrade():
    """Create all configuration tables."""
    logger.info('Running migration: 001_create_config_schema (upgrade)')
    
    try:
        # Create all tables defined in Base metadata
        Base.metadata.create_all(bind=config_engine, checkfirst=True)
        
        logger.info('Successfully created configuration schema tables')
        logger.info('Tables created: users, tiers, api_keys, subscriptions, alert_configs')
        
    except Exception as e:
        logger.error(f'Failed to create configuration schema: {str(e)}')
        raise


def downgrade():
    """Drop all configuration tables."""
    logger.info('Running migration: 001_create_config_schema (downgrade)')
    
    try:
        # Drop tables in reverse order to respect foreign key constraints
        with config_engine.connect() as conn:
            conn.execute(text('DROP TABLE IF EXISTS alert_configs CASCADE'))
            conn.execute(text('DROP TABLE IF EXISTS subscriptions CASCADE'))
            conn.execute(text('DROP TABLE IF EXISTS api_keys CASCADE'))
            conn.execute(text('DROP TABLE IF EXISTS tiers CASCADE'))
            conn.execute(text('DROP TABLE IF EXISTS users CASCADE'))
            conn.commit()
        
        logger.info('Successfully dropped configuration schema tables')
        
    except Exception as e:
        logger.error(f'Failed to drop configuration schema: {str(e)}')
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

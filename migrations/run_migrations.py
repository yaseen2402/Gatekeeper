"""
Migration runner script.

Usage:
    python -m migrations.run_migrations upgrade    # Run all migrations
    python -m migrations.run_migrations downgrade  # Rollback all migrations
"""
import sys
import importlib
from app.main import create_app
from app.logging_config import get_logger

logger = get_logger(__name__)

# List of migration modules in execution order
MIGRATION_MODULES = [
    '001_create_config_schema',
    '002_create_metrics_schema',
]


def run_migrations(direction='upgrade'):
    """
    Run all migrations in the specified direction.
    
    Args:
        direction: 'upgrade' or 'downgrade'
    """
    app = create_app()
    
    with app.app_context():
        modules = MIGRATION_MODULES if direction == 'upgrade' else reversed(MIGRATION_MODULES)
        
        for module_name in modules:
            logger.info(f'Running migration: {module_name} ({direction})')
            
            try:
                # Dynamically import the migration module
                migration_module = importlib.import_module(f'migrations.{module_name}')
                
                if direction == 'upgrade':
                    migration_module.upgrade()
                else:
                    migration_module.downgrade()
                
                logger.info(f'Successfully completed migration: {module_name}')
                
            except Exception as e:
                logger.error(f'Migration {module_name} failed: {str(e)}')
                raise
        
        logger.info(f'All migrations completed successfully ({direction})')


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print('Usage: python -m migrations.run_migrations [upgrade|downgrade]')
        sys.exit(1)
    
    direction = sys.argv[1].lower()
    
    if direction not in ['upgrade', 'downgrade']:
        print('Error: Direction must be "upgrade" or "downgrade"')
        sys.exit(1)
    
    run_migrations(direction)


if __name__ == '__main__':
    main()

"""Flask application factory."""
from flask import Flask
from flask_cors import CORS
from app.config import config_by_name
from app.logging_config import setup_logging, get_logger
from app.errors import register_error_handlers
from app.redis_client import init_redis, close_redis
from app.database import init_postgres, init_timescale, close_sessions
import os
import atexit

logger = get_logger(__name__)


def create_app(config_name: str = None) -> Flask:
    """
    Create and configure Flask application.
    
    Args:
        config_name: Configuration name ('development', 'production', 'testing')
    
    Returns:
        Configured Flask application instance
    """
    # Determine config name
    if config_name is None:
        config_name = os.getenv('FLASK_ENV', 'development')
    
    # Create Flask app
    app = Flask(__name__)
    
    # Load configuration
    config_class = config_by_name.get(config_name, config_by_name['default'])
    app.config.from_object(config_class)
    
    # Setup logging
    setup_logging(
        log_level=app.config['LOG_LEVEL'],
        log_format=app.config['LOG_FORMAT']
    )
    
    logger.info(f'Starting application with config: {config_name}')
    
    # Enable CORS
    CORS(app, expose_headers=[
        'X-RateLimit-Limit-Second', 'X-RateLimit-Remaining-Second', 'X-RateLimit-Reset-Second',
        'X-RateLimit-Limit-Minute', 'X-RateLimit-Remaining-Minute', 'X-RateLimit-Reset-Minute',
        'X-RateLimit-Limit-Hour', 'X-RateLimit-Remaining-Hour', 'X-RateLimit-Reset-Hour',
        'X-RateLimit-Limit-Day', 'X-RateLimit-Remaining-Day', 'X-RateLimit-Reset-Day',
        'X-RateLimit-Limit-Billing-Period', 'X-RateLimit-Remaining-Billing-Period', 'X-RateLimit-Reset-Billing-Period',
        'Retry-After'
    ])
    
    # Initialize Redis
    try:
        init_redis(app)
    except Exception as e:
        logger.error(f'Failed to initialize Redis: {str(e)}')
        # Continue without Redis - will use degraded mode
    
    # Initialize PostgreSQL
    try:
        init_postgres(app)
    except Exception as e:
        logger.error(f'Failed to initialize PostgreSQL: {str(e)}')
        # Continue without PostgreSQL - some features will be unavailable
    
    # Initialize TimescaleDB
    try:
        init_timescale(app)
    except Exception as e:
        logger.error(f'Failed to initialize TimescaleDB: {str(e)}')
        # Continue without TimescaleDB - metrics will not be stored
    
    # Start Usage Aggregator
    try:
        from app.services.usage_aggregator import UsageAggregator
        app.usage_aggregator = UsageAggregator()
        app.usage_aggregator.start()
    except Exception as e:
        logger.error(f'Failed to start Usage Aggregator: {str(e)}')
    
    # Register error handlers
    register_error_handlers(app)
    
    # Setup middleware
    from app.middleware import setup_middleware
    setup_middleware(app)
    
    # Register routes (v1 API)
    from app.routes.health import health_bp
    from app.routes.api_keys import api_keys_bp
    from app.routes.admin import admin_bp
    from app.routes.analytics import analytics_bp
    from app.routes.subscriptions import subscriptions_bp
    from app.routes.protected import protected_bp
    
    app.register_blueprint(health_bp)
    app.register_blueprint(api_keys_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(subscriptions_bp)
    app.register_blueprint(protected_bp)
    
    logger.info('Application initialized successfully')
    
    # Register cleanup handlers
    @app.teardown_appcontext
    def shutdown_session(exception=None):
        """Close database sessions after each request."""
        close_sessions()
    
    # Register cleanup on exit
    atexit.register(cleanup)
    
    return app


def cleanup():
    """Cleanup resources on application shutdown."""
    try:
        logger.info('Shutting down application')
    except:
        pass  # Ignore logging errors during shutdown
    
    # Stop usage tracker and aggregator
    try:
        from flask import current_app
        if hasattr(current_app, 'usage_tracker'):
            current_app.usage_tracker.stop()
        if hasattr(current_app, 'usage_aggregator'):
            current_app.usage_aggregator.stop()
    except:
        pass  # Ignore errors during cleanup
    
    try:
        close_redis()
    except:
        pass  # Ignore errors during cleanup
    
    try:
        close_sessions()
    except:
        pass  # Ignore errors during cleanup


if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=5000)

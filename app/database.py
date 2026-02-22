"""Database connection management."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session, declarative_base
from urllib.parse import quote_plus
from app.logging_config import get_logger

logger = get_logger(__name__)

# Base class for SQLAlchemy models
Base = declarative_base()

# Database engines and sessions
config_engine = None
metrics_engine = None
ConfigSession = None
MetricsSession = None


def init_postgres(app):
    """
    Initialize PostgreSQL connection for configuration database.
    
    Args:
        app: Flask application instance
    """
    global config_engine, ConfigSession
    
    try:
        config_obj = app.config.get_namespace('').get('POSTGRES_URI')
        if callable(config_obj):
            postgres_uri = config_obj()
        else:
            # Build URI from config with URL-encoded password
            password = quote_plus(app.config['POSTGRES_PASSWORD'])
            postgres_uri = (
                f"postgresql://{app.config['POSTGRES_USER']}:{password}"
                f"@{app.config['POSTGRES_HOST']}:{app.config['POSTGRES_PORT']}/{app.config['POSTGRES_DB']}"
            )
        
        config_engine = create_engine(
            postgres_uri,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            echo=False
        )
        
        session_factory = sessionmaker(bind=config_engine)
        ConfigSession = scoped_session(session_factory)
        
        logger.info('PostgreSQL connection initialized', extra={
            'extra_fields': {'database': app.config['POSTGRES_DB']}
        })
        
    except Exception as e:
        logger.error(f'Failed to initialize PostgreSQL: {str(e)}')
        raise


def init_timescale(app):
    """
    Initialize TimescaleDB connection for metrics database.
    
    Args:
        app: Flask application instance
    """
    global metrics_engine, MetricsSession
    
    try:
        # Build URI from config with URL-encoded password
        password = quote_plus(app.config['TIMESCALE_PASSWORD'])
        timescale_uri = (
            f"postgresql://{app.config['TIMESCALE_USER']}:{password}"
            f"@{app.config['TIMESCALE_HOST']}:{app.config['TIMESCALE_PORT']}/{app.config['TIMESCALE_DB']}"
        )
        
        metrics_engine = create_engine(
            timescale_uri,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            echo=False
        )
        
        session_factory = sessionmaker(bind=metrics_engine)
        MetricsSession = scoped_session(session_factory)
        
        logger.info('TimescaleDB connection initialized', extra={
            'extra_fields': {'database': app.config['TIMESCALE_DB']}
        })
        
    except Exception as e:
        logger.error(f'Failed to initialize TimescaleDB: {str(e)}')
        raise


def get_config_session():
    """Get a configuration database session."""
    if ConfigSession is None:
        raise RuntimeError('Configuration database not initialized')
    return ConfigSession()


def get_metrics_session():
    """Get a metrics database session."""
    if MetricsSession is None:
        raise RuntimeError('Metrics database not initialized')
    return MetricsSession()


def close_sessions():
    """Close all database sessions."""
    if ConfigSession:
        ConfigSession.remove()
    if MetricsSession:
        MetricsSession.remove()

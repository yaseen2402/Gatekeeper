"""Redis client management."""
import redis
from typing import Optional
from app.logging_config import get_logger

logger = get_logger(__name__)

# Global Redis client
redis_client: Optional[redis.Redis] = None


def init_redis(app) -> redis.Redis:
    """
    Initialize Redis connection.
    
    Args:
        app: Flask application instance
    
    Returns:
        Redis client instance
    """
    global redis_client
    
    try:
        redis_client = redis.Redis(
            host=app.config['REDIS_HOST'],
            port=app.config['REDIS_PORT'],
            db=app.config['REDIS_DB'],
            password=app.config['REDIS_PASSWORD'],
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
            health_check_interval=30
        )
        
        # Test connection
        redis_client.ping()
        
        logger.info('Redis connection initialized', extra={
            'extra_fields': {
                'host': app.config['REDIS_HOST'],
                'port': app.config['REDIS_PORT'],
                'db': app.config['REDIS_DB']
            }
        })
        
        return redis_client
        
    except redis.ConnectionError as e:
        logger.error(f'Failed to connect to Redis: {str(e)}')
        raise
    except Exception as e:
        logger.error(f'Failed to initialize Redis: {str(e)}')
        raise


def get_redis() -> redis.Redis:
    """
    Get Redis client instance.
    
    Returns:
        Redis client instance
    
    Raises:
        RuntimeError: If Redis is not initialized
    """
    if redis_client is None:
        raise RuntimeError('Redis client not initialized')
    return redis_client


def close_redis():
    """Close Redis connection."""
    global redis_client
    if redis_client:
        try:
            redis_client.close()
            logger.info('Redis connection closed')
        except:
            pass  # Ignore errors during cleanup

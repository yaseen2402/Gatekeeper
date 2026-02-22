"""Flask middleware for API gateway functionality."""
from functools import wraps
from flask import request, g, jsonify
from typing import Optional, Callable
import time

from app.services.api_key_manager import APIKeyManager
from app.services.rate_limiter import RateLimiter
from app.services.usage_tracker import UsageTracker, UsageEvent
from app.database import get_config_session
from app.errors import (
    MissingAPIKeyError,
    InvalidAPIKeyError,
    RevokedAPIKeyError,
    RateLimitExceededError
)
from app.logging_config import get_logger

logger = get_logger(__name__)


def extract_api_key() -> Optional[str]:
    """
    Extract API key from request headers.
    
    Checks both X-API-Key and Authorization headers.
    
    Returns:
        API key string if found, None otherwise
        
    Requirements: 1.4, 1.5
    """
    # Check X-API-Key header
    api_key = request.headers.get('X-API-Key')
    if api_key:
        return api_key
    
    # Check Authorization header (Bearer token format)
    auth_header = request.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        return auth_header[7:]  # Remove 'Bearer ' prefix
    
    return None


def require_api_key(f: Callable) -> Callable:
    """
    Decorator to require API key authentication.
    
    Validates the API key and attaches metadata to request context.
    Returns 401 for invalid or revoked keys.
    
    Usage:
        @app.route('/api/protected')
        @require_api_key
        def protected_endpoint():
            # Access key metadata via g.api_key, g.user_id, g.tier_id
            return {'message': 'success'}
    
    Requirements: 1.4, 1.5
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Extract API key from headers
        raw_key = extract_api_key()
        
        if not raw_key:
            logger.warning('Missing API key in request')
            raise MissingAPIKeyError()
        
        # Validate API key
        db_session = get_config_session()
        try:
            api_key_manager = APIKeyManager(db_session)
            api_key = api_key_manager.validate_key(raw_key)
            
            if not api_key:
                logger.warning('Invalid API key attempted')
                raise InvalidAPIKeyError()
            
            if not api_key.is_active:
                logger.warning(
                    'Revoked API key attempted',
                    extra={'extra_fields': {'key_id': str(api_key.id)}}
                )
                raise RevokedAPIKeyError()
            
            # Attach key metadata to request context
            g.api_key = api_key
            g.api_key_id = str(api_key.id)
            g.user_id = str(api_key.user_id)
            g.tier_id = api_key.tier_id
            
            logger.debug(
                'API key authenticated',
                extra={
                    'extra_fields': {
                        'key_id': str(api_key.id),
                        'user_id': str(api_key.user_id),
                        'tier_id': api_key.tier_id
                    }
                }
            )
            
            return f(*args, **kwargs)
            
        finally:
            db_session.close()
    
    return decorated_function


def apply_rate_limit(f: Callable) -> Callable:
    """
    Decorator to apply rate limiting.
    
    Checks rate limits before processing request.
    Returns 429 with Retry-After header if limit exceeded.
    Increments usage counters if request is allowed.
    
    Must be used after @require_api_key decorator.
    
    Usage:
        @app.route('/api/protected')
        @require_api_key
        @apply_rate_limit
        def protected_endpoint():
            return {'message': 'success'}
    
    Requirements: 3.1, 3.2, 8.4
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Get API key metadata from context (set by require_api_key)
        api_key_id = getattr(g, 'api_key_id', None)
        tier_id = getattr(g, 'tier_id', None)
        
        if not api_key_id or not tier_id:
            logger.error('Rate limit decorator used without API key authentication')
            raise InvalidAPIKeyError('API key authentication required')
        
        # Check rate limits
        from app.services.tier_config_manager import TierConfigManager
        db_session = get_config_session()
        
        try:
            tier_manager = TierConfigManager(db_session)
            rate_limiter = RateLimiter(tier_manager)
            
            # Check if request is within limits
            result = rate_limiter.check_limit(api_key_id, tier_id)
            
            # Store limit info in context for response headers
            g.rate_limit_result = result
            
            if not result.allowed:
                # Find the limit that was exceeded
                exceeded_limit = None
                for limit_info in result.limits:
                    if limit_info.remaining == 0:
                        exceeded_limit = limit_info
                        break
                
                if exceeded_limit:
                    logger.warning(
                        'Rate limit exceeded',
                        extra={
                            'extra_fields': {
                                'api_key_id': api_key_id,
                                'tier_id': tier_id,
                                'window': exceeded_limit.window.value,
                                'limit': exceeded_limit.limit
                            }
                        }
                    )
                    
                    raise RateLimitExceededError(
                        message=f'Rate limit exceeded for {exceeded_limit.window.value} window',
                        limit=exceeded_limit.limit,
                        window=exceeded_limit.window.value,
                        retry_after=result.retry_after or 60
                    )
            
            # Increment usage counters
            rate_limiter.increment_usage(api_key_id, tier_id)
            
            # Proceed with request
            return f(*args, **kwargs)
            
        finally:
            db_session.close()
    
    return decorated_function


def add_rate_limit_headers(response):
    """
    Add rate limit headers to response.
    
    Adds X-RateLimit-* headers for all time windows.
    Should be called in after_request handler.
    
    Headers added:
    - X-RateLimit-Limit-{Window}: Maximum requests allowed
    - X-RateLimit-Remaining-{Window}: Remaining requests
    - X-RateLimit-Reset-{Window}: Unix timestamp when window resets
    - Retry-After: Seconds until next available slot (for 429 responses)
    
    Requirements: 8.1, 8.2, 8.3, 8.4, 8.5
    """
    # Check if rate limit info is available in context
    rate_limit_result = getattr(g, 'rate_limit_result', None)
    
    if rate_limit_result:
        # Add headers for each time window
        for limit_info in rate_limit_result.limits:
            window_name = limit_info.window.value.replace('_', '-').title()
            
            # X-RateLimit-Limit-{Window}
            response.headers[f'X-RateLimit-Limit-{window_name}'] = str(limit_info.limit)
            
            # X-RateLimit-Remaining-{Window}
            response.headers[f'X-RateLimit-Remaining-{window_name}'] = str(limit_info.remaining)
            
            # X-RateLimit-Reset-{Window} (Unix timestamp)
            reset_timestamp = int(limit_info.reset_at.timestamp())
            response.headers[f'X-RateLimit-Reset-{window_name}'] = str(reset_timestamp)
        
        # Add Retry-After header for rate-limited requests
        if not rate_limit_result.allowed and rate_limit_result.retry_after:
            response.headers['Retry-After'] = str(rate_limit_result.retry_after)
    
    return response


def track_usage(response):
    """
    Track API usage after response is sent.
    
    Records request details asynchronously to UsageTracker.
    Should be called in after_request handler.
    
    Requirements: 4.1
    """
    # Get API key metadata from context
    api_key_id = getattr(g, 'api_key_id', None)
    user_id = getattr(g, 'user_id', None)
    tier_id = getattr(g, 'tier_id', None)
    
    # Only track if API key was authenticated
    if not api_key_id:
        return response
    
    # Get request timing info
    request_start_time = getattr(g, 'request_start_time', None)
    if request_start_time:
        response_time_ms = int((time.time() - request_start_time) * 1000)
    else:
        response_time_ms = 0
    
    # Get request/response sizes
    request_size = request.content_length or 0
    response_size = response.content_length or 0
    
    # Create usage event
    event = UsageEvent(
        timestamp=g.get('request_timestamp'),
        api_key_id=api_key_id,
        user_id=user_id,
        tier_id=tier_id,
        endpoint=request.path,
        method=request.method,
        status_code=response.status_code,
        response_time_ms=response_time_ms,
        request_size=request_size,
        response_size=response_size
    )
    
    # Record event asynchronously
    try:
        usage_tracker = getattr(g, 'usage_tracker', None)
        if usage_tracker:
            usage_tracker.record_request(event)
    except Exception as e:
        # Don't fail the request if usage tracking fails
        logger.error(
            f'Failed to track usage: {str(e)}',
            extra={
                'extra_fields': {
                    'api_key_id': api_key_id,
                    'endpoint': request.path
                }
            }
        )
    
    return response


def setup_middleware(app):
    """
    Set up all middleware for the Flask application.
    
    Registers before_request and after_request handlers.
    
    Args:
        app: Flask application instance
    """
    
    @app.before_request
    def before_request_handler():
        """Handler called before each request."""
        from datetime import datetime
        
        # Record request start time for response time calculation
        g.request_start_time = time.time()
        g.request_timestamp = datetime.utcnow()
        
        # Initialize usage tracker if not already done
        if not hasattr(g, 'usage_tracker'):
            # Get or create usage tracker from app context
            if not hasattr(app, 'usage_tracker'):
                app.usage_tracker = UsageTracker()
                app.usage_tracker.start()
            g.usage_tracker = app.usage_tracker
    
    @app.after_request
    def after_request_handler(response):
        """Handler called after each request."""
        # Add rate limit headers
        response = add_rate_limit_headers(response)
        
        # Track usage
        response = track_usage(response)
        
        return response
    
    @app.errorhandler(RateLimitExceededError)
    def handle_rate_limit_error(error: RateLimitExceededError):
        """Handle rate limit exceeded errors with proper headers."""
        from app.errors import format_error_response
        
        response = format_error_response(error)
        
        # Add Retry-After header
        if error.details.get('retryAfter'):
            response.headers['Retry-After'] = str(error.details['retryAfter'])
        
        return response
    
    logger.info('Middleware configured')

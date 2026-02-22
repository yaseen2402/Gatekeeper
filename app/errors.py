"""Base error classes and error response formatting."""
from typing import Dict, Any, Optional
from flask import jsonify


class APIError(Exception):
    """Base class for all API errors."""
    
    status_code = 500
    error_code = 'INTERNAL_ERROR'
    
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert error to dictionary format."""
        error_dict = {
            'error': {
                'code': self.error_code,
                'message': self.message
            }
        }
        if self.details:
            error_dict['error']['details'] = self.details
        return error_dict


class AuthenticationError(APIError):
    """Raised when authentication fails."""
    
    status_code = 401
    error_code = 'AUTHENTICATION_FAILED'


class InvalidAPIKeyError(AuthenticationError):
    """Raised when API key is invalid."""
    
    error_code = 'INVALID_API_KEY'
    
    def __init__(self, message: str = 'Invalid API key', details: Optional[Dict[str, Any]] = None):
        super().__init__(message, details)


class RevokedAPIKeyError(AuthenticationError):
    """Raised when API key has been revoked."""
    
    error_code = 'REVOKED_API_KEY'
    
    def __init__(self, message: str = 'API key has been revoked', details: Optional[Dict[str, Any]] = None):
        super().__init__(message, details)


class MissingAPIKeyError(AuthenticationError):
    """Raised when API key is missing from request."""
    
    error_code = 'MISSING_API_KEY'
    
    def __init__(self, message: str = 'API key is required', details: Optional[Dict[str, Any]] = None):
        super().__init__(message, details)


class RateLimitExceededError(APIError):
    """Raised when rate limit is exceeded."""
    
    status_code = 429
    error_code = 'RATE_LIMIT_EXCEEDED'
    
    def __init__(self, message: str, limit: int, window: str, retry_after: int):
        details = {
            'limit': limit,
            'window': window,
            'retryAfter': retry_after
        }
        super().__init__(message, details)


class ValidationError(APIError):
    """Raised when input validation fails."""
    
    status_code = 400
    error_code = 'VALIDATION_ERROR'


class InvalidTierConfigError(ValidationError):
    """Raised when tier configuration is invalid."""
    
    error_code = 'INVALID_TIER_CONFIG'


class ResourceNotFoundError(APIError):
    """Raised when a requested resource is not found."""
    
    status_code = 404
    error_code = 'RESOURCE_NOT_FOUND'


class TierNotFoundError(ResourceNotFoundError):
    """Raised when tier is not found."""
    
    error_code = 'TIER_NOT_FOUND'


class StateStoreError(APIError):
    """Raised when state store (Redis) operations fail."""
    
    status_code = 503
    error_code = 'STATE_STORE_ERROR'


class DatabaseError(APIError):
    """Raised when database operations fail."""
    
    status_code = 503
    error_code = 'DATABASE_ERROR'


class EventQueueError(APIError):
    """Raised when event queue operations fail."""
    
    status_code = 503
    error_code = 'EVENT_QUEUE_ERROR'


def format_error_response(error: APIError):
    """
    Format error as Flask JSON response.
    
    Args:
        error: APIError instance
    
    Returns:
        Flask JSON response with appropriate status code
    """
    response = jsonify(error.to_dict())
    response.status_code = error.status_code
    return response


def register_error_handlers(app):
    """
    Register error handlers with Flask application.
    
    Args:
        app: Flask application instance
    """
    
    @app.errorhandler(APIError)
    def handle_api_error(error: APIError):
        """Handle all APIError exceptions."""
        return format_error_response(error)
    
    @app.errorhandler(404)
    def handle_not_found(error):
        """Handle 404 errors."""
        api_error = ResourceNotFoundError('Resource not found')
        return format_error_response(api_error)
    
    @app.errorhandler(500)
    def handle_internal_error(error):
        """Handle 500 errors."""
        api_error = APIError('Internal server error')
        return format_error_response(api_error)

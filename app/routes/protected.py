"""Protected endpoints for testing rate limiting and usage tracking."""
from flask import Blueprint, jsonify, request
from app.logging_config import get_logger
from app.middleware import require_api_key, apply_rate_limit

logger = get_logger(__name__)

protected_bp = Blueprint('protected', __name__, url_prefix='/api/protected')


@protected_bp.route('/users', methods=['GET'])
@require_api_key
@apply_rate_limit
def get_users():
    """
    Demo endpoint: Get list of users.
    This endpoint is protected by the API gateway middleware.
    """
    return jsonify({
        'users': [
            {'id': 1, 'name': 'Alice', 'email': 'alice@example.com'},
            {'id': 2, 'name': 'Bob', 'email': 'bob@example.com'},
            {'id': 3, 'name': 'Charlie', 'email': 'charlie@example.com'}
        ]
    }), 200


@protected_bp.route('/data', methods=['GET'])
@require_api_key
@apply_rate_limit
def get_data():
    """
    Demo endpoint: Get some data.
    This endpoint is protected by the API gateway middleware.
    """
    return jsonify({
        'data': {
            'timestamp': '2026-02-19T12:00:00Z',
            'value': 42,
            'status': 'active'
        }
    }), 200


@protected_bp.route('/create', methods=['POST'])
@require_api_key
@apply_rate_limit
def create_resource():
    """
    Demo endpoint: Create a resource.
    This endpoint is protected by the API gateway middleware.
    """
    data = request.get_json() or {}
    
    return jsonify({
        'success': True,
        'message': 'Resource created successfully',
        'resource': {
            'id': 123,
            'data': data,
            'created_at': '2026-02-19T12:00:00Z'
        }
    }), 201


@protected_bp.route('/slow', methods=['GET'])
@require_api_key
@apply_rate_limit
def slow_endpoint():
    """
    Demo endpoint: Simulates a slow response.
    Useful for testing response time tracking.
    """
    import time
    time.sleep(0.5)  # Simulate slow processing
    
    return jsonify({
        'message': 'This endpoint took 500ms to respond'
    }), 200

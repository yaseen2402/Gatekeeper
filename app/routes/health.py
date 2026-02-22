"""Health check blueprint."""
from flask import Blueprint, jsonify
from app.redis_client import get_redis
from app.database import config_engine, metrics_engine

health_bp = Blueprint('health', __name__)


@health_bp.route('/health', methods=['GET'])
def health_check():
    """Basic health check endpoint."""
    return jsonify({'status': 'healthy'}), 200


@health_bp.route('/health/ready', methods=['GET'])
def readiness_check():
    """Readiness check - verifies all dependencies are available."""
    status = {
        'redis': False,
        'postgres': False,
        'timescale': False
    }
    
    # Check Redis
    try:
        redis_client = get_redis()
        redis_client.ping()
        status['redis'] = True
    except Exception:
        pass
    
    # Check PostgreSQL
    try:
        if config_engine:
            with config_engine.connect() as conn:
                conn.execute('SELECT 1')
            status['postgres'] = True
    except Exception:
        pass
    
    # Check TimescaleDB
    try:
        if metrics_engine:
            with metrics_engine.connect() as conn:
                conn.execute('SELECT 1')
            status['timescale'] = True
    except Exception:
        pass
    
    all_ready = all(status.values())
    status_code = 200 if all_ready else 503
    
    return jsonify({
        'ready': all_ready,
        'services': status
    }), status_code

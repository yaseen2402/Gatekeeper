"""Test basic application setup and infrastructure."""
import pytest
from app.main import create_app
from app.config import Config


def test_app_creation():
    """Test that Flask app can be created."""
    app = create_app('testing')
    assert app is not None
    assert app.config['TESTING'] is True


def test_config_loading():
    """Test configuration loading."""
    config = Config()
    assert config.SECRET_KEY is not None
    assert config.REDIS_HOST is not None
    assert config.POSTGRES_HOST is not None
    assert config.TIMESCALE_HOST is not None


def test_postgres_uri_generation():
    """Test PostgreSQL URI generation."""
    config = Config()
    uri = config.POSTGRES_URI
    assert 'postgresql://' in uri
    assert config.POSTGRES_DB in uri


def test_timescale_uri_generation():
    """Test TimescaleDB URI generation."""
    config = Config()
    uri = config.TIMESCALE_URI
    assert 'postgresql://' in uri
    assert config.TIMESCALE_DB in uri


def test_health_endpoint():
    """Test health check endpoint."""
    app = create_app('testing')
    client = app.test_client()
    
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json['status'] == 'healthy'


def test_blueprints_registered():
    """Test that all blueprints are registered."""
    app = create_app('testing')
    
    # Check that blueprints are registered
    blueprint_names = [bp.name for bp in app.blueprints.values()]
    
    assert 'health' in blueprint_names
    assert 'api_keys' in blueprint_names
    assert 'admin' in blueprint_names
    assert 'analytics' in blueprint_names
    assert 'subscriptions' in blueprint_names


def test_error_handlers_registered():
    """Test that error handlers are registered."""
    app = create_app('testing')
    
    # Test 404 handler
    client = app.test_client()
    response = client.get('/nonexistent')
    assert response.status_code == 404
    assert 'error' in response.json

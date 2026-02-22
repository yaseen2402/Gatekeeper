"""Tests for Usage Tracker component."""
import pytest
import time
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock

from app.services.usage_tracker import UsageTracker, UsageEvent
from app.errors import EventQueueError


@pytest.fixture
def usage_event():
    """Create a sample usage event."""
    return UsageEvent(
        timestamp=datetime.utcnow(),
        api_key_id='test-key-123',
        user_id='user-456',
        tier_id='free',
        endpoint='/api/test',
        method='GET',
        status_code=200,
        response_time_ms=150,
        request_size=1024,
        response_size=2048
    )


@pytest.fixture
def tracker():
    """Create a usage tracker instance."""
    tracker = UsageTracker(batch_size=5, flush_interval=0.1)
    return tracker


class TestUsageEvent:
    """Test UsageEvent data model."""
    
    def test_usage_event_creation(self, usage_event):
        """Test creating a usage event with all required fields."""
        assert usage_event.api_key_id == 'test-key-123'
        assert usage_event.user_id == 'user-456'
        assert usage_event.tier_id == 'free'
        assert usage_event.endpoint == '/api/test'
        assert usage_event.method == 'GET'
        assert usage_event.status_code == 200
        assert usage_event.response_time_ms == 150
        assert usage_event.request_size == 1024
        assert usage_event.response_size == 2048
        assert isinstance(usage_event.timestamp, datetime)
    
    def test_usage_event_to_dict(self, usage_event):
        """Test converting usage event to dictionary."""
        data = usage_event.to_dict()
        
        assert data['api_key_id'] == 'test-key-123'
        assert data['user_id'] == 'user-456'
        assert data['tier_id'] == 'free'
        assert data['endpoint'] == '/api/test'
        assert data['method'] == 'GET'
        assert data['status_code'] == 200
        assert data['response_time_ms'] == 150
        assert data['request_size'] == 1024
        assert data['response_size'] == 2048
        assert isinstance(data['timestamp'], str)
    
    def test_usage_event_to_json(self, usage_event):
        """Test converting usage event to JSON."""
        json_str = usage_event.to_json()
        
        assert isinstance(json_str, str)
        assert 'test-key-123' in json_str
        assert 'user-456' in json_str
        assert '/api/test' in json_str
    
    def test_usage_event_from_dict(self, usage_event):
        """Test creating usage event from dictionary."""
        data = usage_event.to_dict()
        restored = UsageEvent.from_dict(data)
        
        assert restored.api_key_id == usage_event.api_key_id
        assert restored.user_id == usage_event.user_id
        assert restored.tier_id == usage_event.tier_id
        assert restored.endpoint == usage_event.endpoint
        assert restored.method == usage_event.method
        assert restored.status_code == usage_event.status_code


class TestUsageTracker:
    """Test UsageTracker component."""
    
    def test_tracker_initialization(self, tracker):
        """Test tracker initializes with correct configuration."""
        assert tracker.batch_size == 5
        assert tracker.flush_interval == 0.1
        assert len(tracker.buffer) == 0
        assert tracker.events_recorded == 0
        assert tracker.events_flushed == 0
        assert tracker.events_dropped == 0
    
    @patch('app.services.usage_tracker.get_redis')
    def test_tracker_start(self, mock_get_redis, tracker):
        """Test starting the tracker."""
        mock_redis = Mock()
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        assert tracker.redis is not None
        assert tracker.flush_thread is not None
        assert tracker.flush_thread.is_alive()
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_record_request_adds_to_buffer(self, mock_get_redis, tracker, usage_event):
        """Test recording a request adds event to buffer."""
        mock_redis = Mock()
        mock_get_redis.return_value = mock_redis
        tracker.start()
        
        tracker.record_request(usage_event)
        
        assert len(tracker.buffer) == 1
        assert tracker.events_recorded == 1
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_buffer_flushes_at_batch_size(self, mock_get_redis, tracker, usage_event):
        """Test buffer flushes when batch size is reached."""
        mock_redis = Mock()
        mock_redis.pipeline.return_value = mock_redis
        mock_redis.execute.return_value = [None] * 5
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Record events up to batch size
        for i in range(5):
            event = UsageEvent(
                timestamp=datetime.utcnow(),
                api_key_id=f'key-{i}',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/test',
                method='GET',
                status_code=200,
                response_time_ms=100,
                request_size=1024,
                response_size=2048
            )
            tracker.record_request(event)
        
        # Give time for flush
        time.sleep(0.2)
        
        # Buffer should be empty after flush
        assert len(tracker.buffer) == 0
        assert tracker.events_recorded == 5
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_periodic_flush(self, mock_get_redis, tracker, usage_event):
        """Test buffer flushes periodically based on interval."""
        mock_redis = Mock()
        mock_redis.pipeline.return_value = mock_redis
        mock_redis.execute.return_value = [None]
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Record one event (below batch size)
        tracker.record_request(usage_event)
        assert len(tracker.buffer) == 1
        
        # Wait for flush interval
        time.sleep(0.2)
        
        # Buffer should be flushed
        assert len(tracker.buffer) == 0
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_manual_flush(self, mock_get_redis, tracker, usage_event):
        """Test manual flush of buffered events."""
        mock_redis = Mock()
        mock_redis.pipeline.return_value = mock_redis
        mock_redis.execute.return_value = [None]
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Record event
        tracker.record_request(usage_event)
        assert len(tracker.buffer) == 1
        
        # Manual flush
        result = tracker.flush()
        
        assert result is True
        assert len(tracker.buffer) == 0
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_graceful_shutdown_flushes_remaining_events(self, mock_get_redis, tracker, usage_event):
        """Test graceful shutdown flushes remaining buffered events."""
        mock_redis = Mock()
        mock_redis.pipeline.return_value = mock_redis
        mock_redis.execute.return_value = [None] * 3
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Record events
        for i in range(3):
            event = UsageEvent(
                timestamp=datetime.utcnow(),
                api_key_id=f'key-{i}',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/test',
                method='GET',
                status_code=200,
                response_time_ms=100,
                request_size=1024,
                response_size=2048
            )
            tracker.record_request(event)
        
        assert len(tracker.buffer) == 3
        
        # Stop tracker (should flush)
        tracker.stop()
        
        # Buffer should be empty
        assert len(tracker.buffer) == 0
        assert tracker.events_recorded == 3
    
    @patch('app.services.usage_tracker.get_redis')
    def test_circuit_breaker_opens_on_failures(self, mock_get_redis, tracker, usage_event):
        """Test circuit breaker opens after consecutive failures."""
        mock_redis = Mock()
        mock_redis.pipeline.side_effect = Exception('Redis connection failed')
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Record events to trigger multiple flushes (need 5 failures to open circuit breaker)
        for i in range(30):
            tracker.record_request(usage_event)
            if i % 5 == 4:  # Trigger flush at batch size
                time.sleep(0.15)  # Wait for flush to complete
        
        # Give time for final flush
        time.sleep(0.2)
        
        # Circuit breaker should be open
        assert tracker.circuit_breaker_open is True
        assert tracker.circuit_breaker_failures >= tracker.CIRCUIT_BREAKER_THRESHOLD
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_events_dropped_when_circuit_breaker_open(self, mock_get_redis, tracker, usage_event):
        """Test events are dropped when circuit breaker is open."""
        mock_redis = Mock()
        mock_redis.pipeline.side_effect = Exception('Redis connection failed')
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Manually open circuit breaker
        tracker._open_circuit_breaker()
        
        # Record events
        for i in range(5):
            tracker.record_request(usage_event)
        
        # Trigger flush
        time.sleep(0.2)
        
        # Events should be dropped
        assert tracker.events_dropped > 0
        
        # Cleanup
        tracker.stop()
    
    @patch('app.services.usage_tracker.get_redis')
    def test_get_stats(self, mock_get_redis, tracker, usage_event):
        """Test getting tracker statistics."""
        mock_redis = Mock()
        mock_redis.pipeline.return_value = mock_redis
        mock_redis.execute.return_value = [None]
        mock_get_redis.return_value = mock_redis
        
        tracker.start()
        
        # Record and flush events
        tracker.record_request(usage_event)
        tracker.flush()
        
        stats = tracker.get_stats()
        
        assert 'events_recorded' in stats
        assert 'events_flushed' in stats
        assert 'events_dropped' in stats
        assert 'buffer_size' in stats
        assert 'circuit_breaker_open' in stats
        
        # Cleanup
        tracker.stop()

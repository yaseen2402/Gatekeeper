"""Tests for Usage Aggregator component."""
import pytest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock
import json

from app.services.usage_aggregator import (
    UsageAggregator,
    AggregatedMetrics,
    EndpointMetricsData
)
from app.services.usage_tracker import UsageEvent


@pytest.fixture
def mock_redis():
    """Mock Redis client."""
    redis_mock = Mock()
    redis_mock.xgroup_create = Mock()
    redis_mock.xreadgroup = Mock(return_value=[])
    redis_mock.xack = Mock()
    return redis_mock


@pytest.fixture
def mock_metrics_session():
    """Mock metrics database session."""
    session_mock = Mock()
    session_mock.merge = Mock()
    session_mock.commit = Mock()
    session_mock.rollback = Mock()
    session_mock.close = Mock()
    return session_mock


@pytest.fixture
def aggregator(mock_redis):
    """Create aggregator instance with mocked Redis."""
    with patch('app.services.usage_aggregator.get_redis', return_value=mock_redis):
        agg = UsageAggregator(
            min_batch_size=10,
            max_batch_size=100,
            batch_timeout_ms=100
        )
        agg.redis = mock_redis
        return agg


@pytest.fixture
def sample_events():
    """Create sample usage events."""
    base_time = datetime(2024, 1, 1, 12, 0, 0)
    
    events = []
    for i in range(10):
        event = UsageEvent(
            timestamp=base_time + timedelta(seconds=i),
            api_key_id='test-key-123',
            user_id='user-456',
            tier_id='free',
            endpoint='/api/test',
            method='GET',
            status_code=200 if i < 8 else 500,  # 8 success, 2 failures
            response_time_ms=100 + i * 10,  # 100, 110, 120, ..., 190
            request_size=1000,
            response_size=2000
        )
        events.append(event)
    
    return events


class TestUsageAggregatorInitialization:
    """Test aggregator initialization."""
    
    def test_initialization(self):
        """Test aggregator initializes with correct configuration."""
        agg = UsageAggregator(
            min_batch_size=50,
            max_batch_size=500,
            batch_timeout_ms=2000
        )
        
        assert agg.min_batch_size == 50
        assert agg.max_batch_size == 500
        assert agg.batch_timeout_ms == 2000
        assert agg.events_consumed == 0
        assert agg.events_processed == 0
        assert agg.batches_processed == 0
    
    def test_start_creates_consumer_group(self, aggregator, mock_redis):
        """Test start creates consumer group."""
        with patch('app.services.usage_aggregator.get_redis', return_value=mock_redis):
            aggregator.start()
            
            mock_redis.xgroup_create.assert_called_once_with(
                'usage_events',
                'aggregator_group',
                id='0',
                mkstream=True
            )
    
    def test_start_handles_existing_consumer_group(self, aggregator, mock_redis):
        """Test start handles existing consumer group gracefully."""
        mock_redis.xgroup_create.side_effect = Exception('BUSYGROUP Consumer Group name already exists')
        
        with patch('app.services.usage_aggregator.get_redis', return_value=mock_redis):
            # Should not raise exception
            aggregator.start()
            
            assert aggregator.consumer_thread is not None


class TestEventConsumption:
    """Test event consumption from Redis Streams."""
    
    def test_read_events_batch_empty(self, aggregator, mock_redis):
        """Test reading from empty stream."""
        mock_redis.xreadgroup.return_value = []
        
        events = aggregator._read_events_batch()
        
        assert events == []
        mock_redis.xreadgroup.assert_called_once()
    
    def test_read_events_batch_with_messages(self, aggregator, mock_redis, sample_events):
        """Test reading events from stream."""
        # Mock stream messages
        stream_messages = []
        for i, event in enumerate(sample_events[:3]):
            message_id = f'1234567890-{i}'
            message_data = {'data': event.to_json()}
            stream_messages.append((message_id, message_data))
        
        mock_redis.xreadgroup.return_value = [
            ('usage_events', stream_messages)
        ]
        
        events = aggregator._read_events_batch()
        
        assert len(events) == 3
        assert all(isinstance(e, UsageEvent) for e in events)
        assert events[0].api_key_id == 'test-key-123'
        
        # Should acknowledge messages
        mock_redis.xack.assert_called_once()
    
    def test_read_events_batch_handles_parse_errors(self, aggregator, mock_redis):
        """Test reading handles malformed messages."""
        # Mock stream with invalid message
        stream_messages = [
            ('msg-1', {'data': 'invalid json'}),
            ('msg-2', {'data': json.dumps({'invalid': 'event'})})
        ]
        
        mock_redis.xreadgroup.return_value = [
            ('usage_events', stream_messages)
        ]
        
        events = aggregator._read_events_batch()
        
        # Should return empty list and not crash
        assert events == []


class TestEventAggregation:
    """Test event aggregation logic."""
    
    def test_aggregate_events_calculates_totals(self, aggregator, sample_events):
        """Test aggregation calculates correct totals."""
        time_bucket = datetime(2024, 1, 1, 12, 0, 0)
        
        metrics = aggregator._aggregate_events(sample_events, time_bucket)
        
        assert metrics.total_requests == 10
        assert metrics.successful_requests == 8  # status 200
        assert metrics.failed_requests == 2  # status 500
        assert metrics.rate_limited_requests == 0
    
    def test_aggregate_events_calculates_response_times(self, aggregator, sample_events):
        """Test aggregation calculates response time metrics."""
        time_bucket = datetime(2024, 1, 1, 12, 0, 0)
        
        metrics = aggregator._aggregate_events(sample_events, time_bucket)
        
        # Response times: 100, 110, 120, ..., 190
        # Average: (100 + 110 + ... + 190) / 10 = 145
        assert metrics.avg_response_time_ms == 145.0
        
        # Percentiles
        assert metrics.p50_response_time_ms == 145  # Median
        assert metrics.p95_response_time_ms >= 180
        assert metrics.p99_response_time_ms >= 185
    
    def test_aggregate_events_calculates_data_transfer(self, aggregator, sample_events):
        """Test aggregation calculates data transfer metrics."""
        time_bucket = datetime(2024, 1, 1, 12, 0, 0)
        
        metrics = aggregator._aggregate_events(sample_events, time_bucket)
        
        assert metrics.total_request_bytes == 10 * 1000  # 10 events * 1000 bytes
        assert metrics.total_response_bytes == 10 * 2000  # 10 events * 2000 bytes
    
    def test_aggregate_events_creates_endpoint_breakdown(self, aggregator):
        """Test aggregation creates endpoint breakdown."""
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        
        events = [
            UsageEvent(
                timestamp=base_time,
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/users',
                method='GET',
                status_code=200,
                response_time_ms=100,
                request_size=500,
                response_size=1000
            ),
            UsageEvent(
                timestamp=base_time,
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/posts',
                method='GET',
                status_code=200,
                response_time_ms=150,
                request_size=500,
                response_size=1000
            ),
            UsageEvent(
                timestamp=base_time,
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/users',
                method='POST',
                status_code=201,
                response_time_ms=200,
                request_size=500,
                response_size=1000
            )
        ]
        
        metrics = aggregator._aggregate_events(events, base_time)
        
        assert len(metrics.endpoint_breakdown) == 2
        assert '/api/users' in metrics.endpoint_breakdown
        assert '/api/posts' in metrics.endpoint_breakdown
        
        users_metrics = metrics.endpoint_breakdown['/api/users']
        assert users_metrics.request_count == 2
        assert users_metrics.success_count == 2
        assert users_metrics.avg_response_time_ms == 150.0  # (100 + 200) / 2
    
    def test_aggregate_events_empty_list_raises_error(self, aggregator):
        """Test aggregation with empty list raises error."""
        time_bucket = datetime(2024, 1, 1, 12, 0, 0)
        
        with pytest.raises(ValueError, match='Cannot aggregate empty event list'):
            aggregator._aggregate_events([], time_bucket)
    
    def test_aggregate_events_single_event(self, aggregator):
        """Test aggregation with single event."""
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        
        event = UsageEvent(
            timestamp=base_time,
            api_key_id='key-1',
            user_id='user-1',
            tier_id='free',
            endpoint='/api/test',
            method='GET',
            status_code=200,
            response_time_ms=150,
            request_size=1000,
            response_size=2000
        )
        
        metrics = aggregator._aggregate_events([event], base_time)
        
        assert metrics.total_requests == 1
        assert metrics.successful_requests == 1
        assert metrics.avg_response_time_ms == 150.0
        assert metrics.p50_response_time_ms == 150
        assert metrics.p95_response_time_ms == 150
        assert metrics.p99_response_time_ms == 150


class TestEventGrouping:
    """Test event grouping by time bucket."""
    
    def test_group_events_by_bucket(self, aggregator):
        """Test events are grouped by API key and time bucket."""
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        
        events = [
            UsageEvent(
                timestamp=base_time + timedelta(seconds=10),
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/test',
                method='GET',
                status_code=200,
                response_time_ms=100,
                request_size=1000,
                response_size=2000
            ),
            UsageEvent(
                timestamp=base_time + timedelta(seconds=30),
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/test',
                method='GET',
                status_code=200,
                response_time_ms=100,
                request_size=1000,
                response_size=2000
            ),
            UsageEvent(
                timestamp=base_time + timedelta(minutes=1, seconds=10),
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                endpoint='/api/test',
                method='GET',
                status_code=200,
                response_time_ms=100,
                request_size=1000,
                response_size=2000
            )
        ]
        
        grouped = aggregator._group_events_by_bucket(events)
        
        # Should have 2 groups (2 different time buckets)
        assert len(grouped) == 2
        
        # First bucket should have 2 events
        bucket_1 = datetime(2024, 1, 1, 12, 0, 0)
        assert len(grouped[('key-1', bucket_1)]) == 2
        
        # Second bucket should have 1 event
        bucket_2 = datetime(2024, 1, 1, 12, 1, 0)
        assert len(grouped[('key-1', bucket_2)]) == 1
    
    def test_get_time_bucket_rounds_down(self, aggregator):
        """Test time bucket rounds down to minute."""
        timestamp = datetime(2024, 1, 1, 12, 34, 56, 789000)
        
        bucket = aggregator._get_time_bucket(timestamp)
        
        assert bucket == datetime(2024, 1, 1, 12, 34, 0)


class TestMetricsPersistence:
    """Test metrics persistence to database."""
    
    def test_store_metrics(self, aggregator, mock_metrics_session):
        """Test metrics are stored in database."""
        with patch('app.services.usage_aggregator.get_metrics_session', return_value=mock_metrics_session):
            metrics = AggregatedMetrics(
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                time_window=datetime(2024, 1, 1, 12, 0, 0),
                granularity='minute',
                total_requests=100,
                successful_requests=95,
                failed_requests=5,
                rate_limited_requests=0,
                avg_response_time_ms=150.0,
                p50_response_time_ms=140,
                p95_response_time_ms=200,
                p99_response_time_ms=250,
                total_request_bytes=100000,
                total_response_bytes=200000,
                endpoint_breakdown={
                    '/api/test': EndpointMetricsData(
                        endpoint='/api/test',
                        request_count=100,
                        success_count=95,
                        avg_response_time_ms=150.0
                    )
                }
            )
            
            aggregator._store_metrics(metrics)
            
            # Should merge minute metrics
            assert mock_metrics_session.merge.call_count == 2  # 1 minute + 1 endpoint
            mock_metrics_session.commit.assert_called_once()
            mock_metrics_session.close.assert_called_once()
    
    def test_store_metrics_handles_errors(self, aggregator, mock_metrics_session):
        """Test store metrics handles database errors."""
        mock_metrics_session.merge.side_effect = Exception('Database error')
        
        with patch('app.services.usage_aggregator.get_metrics_session', return_value=mock_metrics_session):
            metrics = AggregatedMetrics(
                api_key_id='key-1',
                user_id='user-1',
                tier_id='free',
                time_window=datetime(2024, 1, 1, 12, 0, 0),
                granularity='minute',
                total_requests=100,
                successful_requests=95,
                failed_requests=5,
                rate_limited_requests=0,
                avg_response_time_ms=150.0,
                p50_response_time_ms=140,
                p95_response_time_ms=200,
                p99_response_time_ms=250,
                total_request_bytes=100000,
                total_response_bytes=200000,
                endpoint_breakdown={}
            )
            
            with pytest.raises(Exception, match='Database error'):
                aggregator._store_metrics(metrics)
            
            mock_metrics_session.rollback.assert_called_once()
            mock_metrics_session.close.assert_called_once()


class TestProcessEvents:
    """Test end-to-end event processing."""
    
    def test_process_events_empty_list(self, aggregator):
        """Test processing empty event list."""
        # Should not raise error
        aggregator.process_events([])
        
        assert aggregator.events_processed == 0
        assert aggregator.batches_processed == 0
    
    def test_process_events_groups_and_aggregates(self, aggregator, sample_events, mock_metrics_session):
        """Test process events groups, aggregates, and stores."""
        with patch('app.services.usage_aggregator.get_metrics_session', return_value=mock_metrics_session):
            aggregator.process_events(sample_events)
            
            assert aggregator.events_processed == 10
            assert aggregator.batches_processed == 1
            
            # Should store metrics
            mock_metrics_session.merge.assert_called()
            mock_metrics_session.commit.assert_called()


class TestPercentileCalculation:
    """Test percentile calculation."""
    
    def test_percentile_empty_list(self, aggregator):
        """Test percentile with empty list."""
        result = aggregator._percentile([], 50)
        assert result == 0
    
    def test_percentile_single_value(self, aggregator):
        """Test percentile with single value."""
        result = aggregator._percentile([100], 50)
        assert result == 100
    
    def test_percentile_multiple_values(self, aggregator):
        """Test percentile with multiple values."""
        values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        
        p50 = aggregator._percentile(values, 50)
        assert p50 == 55  # Median
        
        p95 = aggregator._percentile(values, 95)
        assert p95 >= 90
        
        p99 = aggregator._percentile(values, 99)
        assert p99 >= 95


class TestAggregatorStats:
    """Test aggregator statistics."""
    
    def test_get_stats(self, aggregator):
        """Test get_stats returns correct statistics."""
        aggregator.events_consumed = 100
        aggregator.events_processed = 95
        aggregator.batches_processed = 10
        
        stats = aggregator.get_stats()
        
        assert stats['events_consumed'] == 100
        assert stats['events_processed'] == 95
        assert stats['batches_processed'] == 10
        assert 'is_running' in stats

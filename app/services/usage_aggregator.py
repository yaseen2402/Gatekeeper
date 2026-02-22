"""Usage Aggregator for consuming and aggregating usage events."""
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
from dataclasses import dataclass
import threading
import time
import json
import statistics

from app.redis_client import get_redis
from app.database import get_metrics_session
from app.models.metrics_models import UsageMetricsMinute, EndpointMetrics
from app.services.usage_tracker import UsageEvent
from app.logging_config import get_logger
from app.errors import EventQueueError

logger = get_logger(__name__)


@dataclass
class AggregatedMetrics:
    """
    Aggregated metrics for a time window.
    
    Requirements: 4.3, 4.4
    """
    api_key_id: str
    user_id: str
    tier_id: str
    time_window: datetime
    granularity: str  # 'minute', 'hour', 'day'
    
    total_requests: int
    successful_requests: int
    failed_requests: int
    rate_limited_requests: int
    
    avg_response_time_ms: float
    p50_response_time_ms: int
    p95_response_time_ms: int
    p99_response_time_ms: int
    
    total_request_bytes: int
    total_response_bytes: int
    
    endpoint_breakdown: Dict[str, 'EndpointMetrics']


@dataclass
class EndpointMetricsData:
    """Metrics for a specific endpoint."""
    endpoint: str
    request_count: int
    success_count: int
    avg_response_time_ms: float


class UsageAggregator:
    """
    Usage aggregator with event queue consumer and metrics computation.
    
    Consumes usage events from Redis Streams, computes aggregated metrics,
    and stores them in TimescaleDB.
    
    Requirements: 4.3, 4.4, 4.5
    """
    
    # Consumer configuration
    STREAM_KEY = "usage_events"
    CONSUMER_GROUP = "aggregator_group"
    CONSUMER_NAME = "aggregator_1"
    
    # Batch processing configuration
    MIN_BATCH_SIZE = 100
    MAX_BATCH_SIZE = 1000
    BATCH_TIMEOUT_MS = 1000  # 1 second
    
    # Aggregation configuration
    AGGREGATION_WINDOW_SECONDS = 60  # 1-minute granularity
    
    def __init__(
        self,
        min_batch_size: int = MIN_BATCH_SIZE,
        max_batch_size: int = MAX_BATCH_SIZE,
        batch_timeout_ms: int = BATCH_TIMEOUT_MS
    ):
        """
        Initialize Usage Aggregator.
        
        Args:
            min_batch_size: Minimum events to process in a batch
            max_batch_size: Maximum events to process in a batch
            batch_timeout_ms: Maximum time to wait for batch (milliseconds)
        """
        self.min_batch_size = min_batch_size
        self.max_batch_size = max_batch_size
        self.batch_timeout_ms = batch_timeout_ms
        
        # Consumer thread
        self.consumer_thread: Optional[threading.Thread] = None
        self.stop_event = threading.Event()
        
        # Redis client
        self.redis = None
        
        # Statistics
        self.events_consumed = 0
        self.events_processed = 0
        self.batches_processed = 0
        
        logger.info(
            'Usage Aggregator initialized',
            extra={
                'extra_fields': {
                    'min_batch_size': min_batch_size,
                    'max_batch_size': max_batch_size,
                    'batch_timeout_ms': batch_timeout_ms
                }
            }
        )
    
    def start(self):
        """
        Start the usage aggregator consumer.
        
        Initializes Redis connection, creates consumer group, and starts
        the consumer thread.
        
        Requirements: 4.3
        """
        try:
            self.redis = get_redis()
        except Exception as e:
            logger.error(f'Failed to initialize Redis for aggregator: {str(e)}')
            raise
        
        # Create consumer group if it doesn't exist
        try:
            self.redis.xgroup_create(
                self.STREAM_KEY,
                self.CONSUMER_GROUP,
                id='0',
                mkstream=True
            )
            logger.info(f'Created consumer group: {self.CONSUMER_GROUP}')
        except Exception as e:
            # Group might already exist
            if 'BUSYGROUP' not in str(e):
                logger.error(f'Failed to create consumer group: {str(e)}')
                raise
            logger.info(f'Consumer group already exists: {self.CONSUMER_GROUP}')
        
        # Start consumer thread
        self.stop_event.clear()
        self.consumer_thread = threading.Thread(target=self._consumer_worker, daemon=True)
        self.consumer_thread.start()
        
        logger.info('Usage Aggregator started')
    
    def stop(self, timeout: float = 10.0):
        """
        Stop the usage aggregator.
        
        Args:
            timeout: Maximum time to wait for consumer thread (seconds)
        """
        logger.info('Stopping Usage Aggregator...')
        
        # Signal stop to consumer thread
        self.stop_event.set()
        
        # Wait for thread to finish
        if self.consumer_thread and self.consumer_thread.is_alive():
            self.consumer_thread.join(timeout=timeout)
        
        logger.info(
            'Usage Aggregator stopped',
            extra={
                'extra_fields': {
                    'events_consumed': self.events_consumed,
                    'events_processed': self.events_processed,
                    'batches_processed': self.batches_processed
                }
            }
        )
    
    def _consumer_worker(self):
        """
        Background worker that consumes events from the queue.
        
        Runs in a separate thread and processes events in batches.
        
        Requirements: 4.3
        """
        logger.info('Consumer worker started')
        
        while not self.stop_event.is_set():
            try:
                # Read events from stream
                events = self._read_events_batch()
                
                if events:
                    # Process the batch
                    self.process_events(events)
                else:
                    # No events, wait a bit
                    time.sleep(0.1)
                    
            except Exception as e:
                logger.error(
                    f'Error in consumer worker: {str(e)}',
                    extra={'extra_fields': {'error': str(e)}}
                )
                time.sleep(1)  # Back off on error
        
        logger.info('Consumer worker stopped')
    
    def _read_events_batch(self) -> List[UsageEvent]:
        """
        Read a batch of events from Redis Streams.
        
        Returns:
            List of UsageEvent objects
        
        Requirements: 4.3
        """
        try:
            # Read from stream using consumer group
            messages = self.redis.xreadgroup(
                self.CONSUMER_GROUP,
                self.CONSUMER_NAME,
                {self.STREAM_KEY: '>'},
                count=self.max_batch_size,
                block=self.batch_timeout_ms
            )
            
            if not messages:
                return []
            
            # Parse events
            events = []
            message_ids = []
            
            for stream_name, stream_messages in messages:
                for message_id, message_data in stream_messages:
                    try:
                        # Parse event data
                        event_json = message_data.get('data')
                        if event_json:
                            event_dict = json.loads(event_json)
                            event = UsageEvent.from_dict(event_dict)
                            events.append(event)
                            message_ids.append(message_id)
                            self.events_consumed += 1
                    except Exception as e:
                        logger.error(
                            f'Failed to parse event: {str(e)}',
                            extra={'extra_fields': {'message_id': message_id}}
                        )
            
            # Acknowledge messages
            if message_ids:
                self.redis.xack(self.STREAM_KEY, self.CONSUMER_GROUP, *message_ids)
            
            return events
            
        except Exception as e:
            logger.error(f'Failed to read events from stream: {str(e)}')
            return []
    
    def process_events(self, events: List[UsageEvent]) -> None:
        """
        Process a batch of usage events.
        
        Aggregates events and stores metrics in the database.
        
        Args:
            events: List of UsageEvent objects to process
        
        Requirements: 4.3, 4.4
        """
        if not events:
            return
        
        logger.debug(
            f'Processing batch of {len(events)} events',
            extra={'extra_fields': {'event_count': len(events)}}
        )
        
        try:
            # Group events by API key and time bucket
            grouped_events = self._group_events_by_bucket(events)
            
            # Aggregate each group
            for (api_key_id, time_bucket), event_group in grouped_events.items():
                metrics = self._aggregate_events(event_group, time_bucket)
                self._store_metrics(metrics)
            
            self.events_processed += len(events)
            self.batches_processed += 1
            
            logger.debug(
                f'Batch processed successfully',
                extra={
                    'extra_fields': {
                        'events_processed': len(events),
                        'total_processed': self.events_processed
                    }
                }
            )
            
        except Exception as e:
            logger.error(
                f'Failed to process events: {str(e)}',
                extra={'extra_fields': {'event_count': len(events), 'error': str(e)}}
            )
            raise
    
    def _group_events_by_bucket(
        self,
        events: List[UsageEvent]
    ) -> Dict[tuple, List[UsageEvent]]:
        """
        Group events by API key and time bucket.
        
        Args:
            events: List of events to group
        
        Returns:
            Dictionary mapping (api_key_id, time_bucket) to list of events
        """
        grouped = {}
        
        for event in events:
            # Calculate time bucket (round down to minute)
            time_bucket = self._get_time_bucket(event.timestamp)
            key = (event.api_key_id, time_bucket)
            
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(event)
        
        return grouped
    
    def _get_time_bucket(self, timestamp: datetime) -> datetime:
        """
        Get the time bucket for a timestamp.
        
        Rounds down to the nearest minute.
        
        Args:
            timestamp: Timestamp to bucket
        
        Returns:
            Time bucket (start of minute)
        """
        return timestamp.replace(second=0, microsecond=0)
    
    def _aggregate_events(
        self,
        events: List[UsageEvent],
        time_bucket: datetime
    ) -> AggregatedMetrics:
        """
        Aggregate a list of events into metrics.
        
        Args:
            events: List of events to aggregate
            time_bucket: Time bucket for the metrics
        
        Returns:
            AggregatedMetrics object
        
        Requirements: 4.3, 4.4
        """
        if not events:
            raise ValueError('Cannot aggregate empty event list')
        
        # Get common attributes from first event
        first_event = events[0]
        api_key_id = first_event.api_key_id
        user_id = first_event.user_id
        tier_id = first_event.tier_id
        
        # Calculate request counts
        total_requests = len(events)
        successful_requests = sum(1 for e in events if 200 <= e.status_code < 300)
        failed_requests = sum(1 for e in events if e.status_code >= 500)
        rate_limited_requests = sum(1 for e in events if e.status_code == 429)
        
        # Calculate response time metrics
        response_times = [e.response_time_ms for e in events]
        avg_response_time_ms = statistics.mean(response_times)
        
        # Calculate percentiles
        sorted_times = sorted(response_times)
        p50_response_time_ms = self._percentile(sorted_times, 50)
        p95_response_time_ms = self._percentile(sorted_times, 95)
        p99_response_time_ms = self._percentile(sorted_times, 99)
        
        # Calculate data transfer metrics
        total_request_bytes = sum(e.request_size for e in events)
        total_response_bytes = sum(e.response_size for e in events)
        
        # Calculate endpoint breakdown
        endpoint_breakdown = self._aggregate_by_endpoint(events)
        
        return AggregatedMetrics(
            api_key_id=api_key_id,
            user_id=user_id,
            tier_id=tier_id,
            time_window=time_bucket,
            granularity='minute',
            total_requests=total_requests,
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            rate_limited_requests=rate_limited_requests,
            avg_response_time_ms=avg_response_time_ms,
            p50_response_time_ms=p50_response_time_ms,
            p95_response_time_ms=p95_response_time_ms,
            p99_response_time_ms=p99_response_time_ms,
            total_request_bytes=total_request_bytes,
            total_response_bytes=total_response_bytes,
            endpoint_breakdown=endpoint_breakdown
        )
    
    def _percentile(self, sorted_values: List[int], percentile: int) -> int:
        """
        Calculate percentile from sorted values.
        
        Args:
            sorted_values: List of values (must be sorted)
            percentile: Percentile to calculate (0-100)
        
        Returns:
            Percentile value
        """
        if not sorted_values:
            return 0
        
        if len(sorted_values) == 1:
            return sorted_values[0]
        
        # Use nearest-rank method
        rank = (percentile / 100.0) * (len(sorted_values) - 1)
        lower_index = int(rank)
        upper_index = min(lower_index + 1, len(sorted_values) - 1)
        
        # Linear interpolation
        fraction = rank - lower_index
        return int(
            sorted_values[lower_index] * (1 - fraction) +
            sorted_values[upper_index] * fraction
        )
    
    def _aggregate_by_endpoint(
        self,
        events: List[UsageEvent]
    ) -> Dict[str, EndpointMetricsData]:
        """
        Aggregate events by endpoint.
        
        Args:
            events: List of events to aggregate
        
        Returns:
            Dictionary mapping endpoint to metrics
        """
        endpoint_groups = {}
        
        # Group by endpoint
        for event in events:
            if event.endpoint not in endpoint_groups:
                endpoint_groups[event.endpoint] = []
            endpoint_groups[event.endpoint].append(event)
        
        # Calculate metrics for each endpoint
        endpoint_metrics = {}
        for endpoint, endpoint_events in endpoint_groups.items():
            request_count = len(endpoint_events)
            success_count = sum(
                1 for e in endpoint_events if 200 <= e.status_code < 300
            )
            avg_response_time_ms = statistics.mean(
                e.response_time_ms for e in endpoint_events
            )
            
            endpoint_metrics[endpoint] = EndpointMetricsData(
                endpoint=endpoint,
                request_count=request_count,
                success_count=success_count,
                avg_response_time_ms=avg_response_time_ms
            )
        
        return endpoint_metrics
    
    def _store_metrics(self, metrics: AggregatedMetrics) -> None:
        """
        Store aggregated metrics in TimescaleDB.
        
        Args:
            metrics: AggregatedMetrics to store
        
        Requirements: 4.3, 4.5
        """
        session = get_metrics_session()
        
        try:
            # Store minute-level metrics
            minute_metrics = UsageMetricsMinute(
                time_bucket=metrics.time_window,
                api_key_id=metrics.api_key_id,
                user_id=metrics.user_id,
                tier_id=metrics.tier_id,
                total_requests=metrics.total_requests,
                successful_requests=metrics.successful_requests,
                failed_requests=metrics.failed_requests,
                rate_limited_requests=metrics.rate_limited_requests,
                avg_response_time_ms=metrics.avg_response_time_ms,
                p50_response_time_ms=metrics.p50_response_time_ms,
                p95_response_time_ms=metrics.p95_response_time_ms,
                p99_response_time_ms=metrics.p99_response_time_ms,
                total_request_bytes=metrics.total_request_bytes,
                total_response_bytes=metrics.total_response_bytes
            )
            
            # Merge (upsert) to handle duplicate time buckets
            session.merge(minute_metrics)
            
            # Store endpoint metrics
            for endpoint, endpoint_data in metrics.endpoint_breakdown.items():
                endpoint_metric = EndpointMetrics(
                    time_bucket=metrics.time_window,
                    api_key_id=metrics.api_key_id,
                    endpoint=endpoint,
                    request_count=endpoint_data.request_count,
                    success_count=endpoint_data.success_count,
                    avg_response_time_ms=endpoint_data.avg_response_time_ms
                )
                session.merge(endpoint_metric)
            
            session.commit()
            
            logger.debug(
                'Metrics stored successfully',
                extra={
                    'extra_fields': {
                        'api_key_id': metrics.api_key_id,
                        'time_bucket': metrics.time_window.isoformat(),
                        'total_requests': metrics.total_requests
                    }
                }
            )
            
        except Exception as e:
            session.rollback()
            logger.error(
                f'Failed to store metrics: {str(e)}',
                extra={
                    'extra_fields': {
                        'api_key_id': metrics.api_key_id,
                        'time_bucket': metrics.time_window.isoformat(),
                        'error': str(e)
                    }
                }
            )
            raise
        finally:
            session.close()
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get aggregator statistics.
        
        Returns:
            Dictionary with statistics
        """
        return {
            'events_consumed': self.events_consumed,
            'events_processed': self.events_processed,
            'batches_processed': self.batches_processed,
            'is_running': self.consumer_thread and self.consumer_thread.is_alive()
        }

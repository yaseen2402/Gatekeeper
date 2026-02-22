"""Usage Tracker for recording API usage events."""
from typing import Optional, Dict, Any, List
from datetime import datetime
from dataclasses import dataclass, asdict
import threading
import time
import json
from queue import Queue, Empty

from app.redis_client import get_redis
from app.logging_config import get_logger
from app.errors import EventQueueError

logger = get_logger(__name__)


@dataclass
class UsageEvent:
    """
    Data model for API usage events.
    
    Records all relevant information about an API request for analytics.
    
    Requirements: 4.1
    """
    timestamp: datetime
    api_key_id: str
    user_id: str
    tier_id: str
    endpoint: str
    method: str
    status_code: int
    response_time_ms: int
    request_size: int
    response_size: int
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        data = asdict(self)
        # Convert datetime to ISO format string
        data['timestamp'] = self.timestamp.isoformat()
        return data
    
    def to_json(self) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict())
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'UsageEvent':
        """Create UsageEvent from dictionary."""
        # Convert timestamp string back to datetime
        if isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'].replace('Z', '+00:00'))
        return cls(**data)


class UsageTracker:
    """
    Usage tracker with in-memory buffering and event queue integration.
    
    Provides non-blocking recording of API usage events with automatic
    batching and flushing to an event queue (Redis Streams).
    
    Requirements: 4.1, 4.2
    """
    
    # Buffer configuration
    DEFAULT_BATCH_SIZE = 100
    DEFAULT_FLUSH_INTERVAL = 1.0  # seconds
    
    # Redis Streams configuration
    STREAM_KEY = "usage_events"
    MAX_STREAM_LENGTH = 100000  # Trim stream to prevent unbounded growth
    
    # Circuit breaker configuration
    CIRCUIT_BREAKER_THRESHOLD = 5  # failures before opening
    CIRCUIT_BREAKER_TIMEOUT = 30  # seconds before attempting to close
    
    def __init__(
        self,
        batch_size: int = DEFAULT_BATCH_SIZE,
        flush_interval: float = DEFAULT_FLUSH_INTERVAL
    ):
        """
        Initialize Usage Tracker.
        
        Args:
            batch_size: Number of events to buffer before flushing
            flush_interval: Maximum time (seconds) to wait before flushing
        """
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        
        # In-memory buffer
        self.buffer: List[UsageEvent] = []
        self.buffer_lock = threading.Lock()
        
        # Background flush thread
        self.flush_thread: Optional[threading.Thread] = None
        self.stop_event = threading.Event()
        
        # Circuit breaker state
        self.circuit_breaker_failures = 0
        self.circuit_breaker_open = False
        self.circuit_breaker_open_time: Optional[float] = None
        
        # Redis client
        self.redis = None
        
        # Statistics
        self.events_recorded = 0
        self.events_dropped = 0
        self.events_flushed = 0
        
        logger.info(
            'Usage Tracker initialized',
            extra={
                'extra_fields': {
                    'batch_size': batch_size,
                    'flush_interval': flush_interval
                }
            }
        )
    
    def start(self):
        """
        Start the usage tracker background thread.
        
        Initializes Redis connection and starts the flush thread.
        """
        try:
            self.redis = get_redis()
        except Exception as e:
            logger.error(f'Failed to initialize Redis for usage tracker: {str(e)}')
            raise
        
        # Start background flush thread
        self.stop_event.clear()
        self.flush_thread = threading.Thread(target=self._flush_worker, daemon=True)
        self.flush_thread.start()
        
        logger.info('Usage Tracker started')
    
    def stop(self, timeout: float = 5.0):
        """
        Stop the usage tracker and flush remaining events.
        
        Args:
            timeout: Maximum time to wait for flush (seconds)
        
        Requirements: 4.2
        """
        logger.info('Stopping Usage Tracker...')
        
        # Signal stop to background thread
        self.stop_event.set()
        
        # Wait for thread to finish
        if self.flush_thread and self.flush_thread.is_alive():
            self.flush_thread.join(timeout=timeout)
        
        # Final flush of remaining events
        self._flush_buffer(force=True)
        
        logger.info(
            'Usage Tracker stopped',
            extra={
                'extra_fields': {
                    'events_recorded': self.events_recorded,
                    'events_flushed': self.events_flushed,
                    'events_dropped': self.events_dropped
                }
            }
        )
    
    def record_request(self, event: UsageEvent) -> None:
        """
        Record an API usage event (non-blocking).
        
        Adds the event to the in-memory buffer. If the buffer reaches
        the batch size, it will be flushed asynchronously.
        
        Args:
            event: UsageEvent to record
        
        Requirements: 4.1
        """
        with self.buffer_lock:
            self.buffer.append(event)
            self.events_recorded += 1
            
            # Check if we should flush immediately
            should_flush = len(self.buffer) >= self.batch_size
        
        # Flush outside the lock to avoid blocking
        if should_flush:
            self._flush_buffer()
        
        logger.debug(
            'Usage event recorded',
            extra={
                'extra_fields': {
                    'api_key_id': event.api_key_id,
                    'endpoint': event.endpoint,
                    'status_code': event.status_code,
                    'buffer_size': len(self.buffer)
                }
            }
        )
    
    def flush(self, timeout: float = 5.0) -> bool:
        """
        Manually flush all buffered events.
        
        Args:
            timeout: Maximum time to wait for flush (seconds)
        
        Returns:
            True if flush succeeded, False otherwise
        
        Requirements: 4.2
        """
        return self._flush_buffer(force=True)
    
    def _flush_worker(self):
        """
        Background worker that periodically flushes the buffer.
        
        Runs in a separate thread and flushes events at regular intervals.
        """
        logger.info('Flush worker started')
        
        while not self.stop_event.is_set():
            # Wait for flush interval or stop signal
            self.stop_event.wait(timeout=self.flush_interval)
            
            # Flush buffer if not empty
            if len(self.buffer) > 0:
                self._flush_buffer()
        
        logger.info('Flush worker stopped')
    
    def _flush_buffer(self, force: bool = False) -> bool:
        """
        Flush buffered events to the event queue.
        
        Args:
            force: If True, flush even if circuit breaker is open
        
        Returns:
            True if flush succeeded, False otherwise
        
        Requirements: 4.2
        """
        # Check circuit breaker
        if not force and self._is_circuit_breaker_open():
            logger.warning('Circuit breaker open, dropping events')
            with self.buffer_lock:
                dropped_count = len(self.buffer)
                self.events_dropped += dropped_count
                self.buffer.clear()
            return False
        
        # Get events to flush
        with self.buffer_lock:
            if not self.buffer:
                return True
            
            events_to_flush = self.buffer.copy()
            self.buffer.clear()
        
        # Write to event queue
        try:
            self._write_to_queue(events_to_flush)
            
            # Reset circuit breaker on success
            self.circuit_breaker_failures = 0
            self.circuit_breaker_open = False
            self.circuit_breaker_open_time = None
            
            self.events_flushed += len(events_to_flush)
            
            logger.debug(
                'Events flushed to queue',
                extra={
                    'extra_fields': {
                        'event_count': len(events_to_flush),
                        'total_flushed': self.events_flushed
                    }
                }
            )
            
            return True
            
        except Exception as e:
            logger.error(
                f'Failed to flush events to queue: {str(e)}',
                extra={
                    'extra_fields': {
                        'event_count': len(events_to_flush),
                        'error': str(e)
                    }
                }
            )
            
            # Increment circuit breaker failures
            self.circuit_breaker_failures += 1
            
            # Open circuit breaker if threshold reached
            if self.circuit_breaker_failures >= self.CIRCUIT_BREAKER_THRESHOLD:
                self._open_circuit_breaker()
            
            # Drop events
            self.events_dropped += len(events_to_flush)
            
            return False
    
    def _write_to_queue(self, events: List[UsageEvent]) -> None:
        """
        Write events to Redis Streams.
        
        Args:
            events: List of events to write
        
        Raises:
            EventQueueError: If write fails
        
        Requirements: 4.2
        """
        if not self.redis:
            raise EventQueueError('Redis client not initialized')
        
        try:
            # Use pipeline for batch write
            pipe = self.redis.pipeline()
            
            for event in events:
                # Add event to stream
                pipe.xadd(
                    self.STREAM_KEY,
                    {'data': event.to_json()},
                    maxlen=self.MAX_STREAM_LENGTH,
                    approximate=True
                )
            
            # Execute pipeline
            pipe.execute()
            
        except Exception as e:
            raise EventQueueError(f'Failed to write to event queue: {str(e)}')
    
    def _is_circuit_breaker_open(self) -> bool:
        """
        Check if circuit breaker is open.
        
        Returns:
            True if circuit breaker is open, False otherwise
        """
        if not self.circuit_breaker_open:
            return False
        
        # Check if timeout has elapsed
        if self.circuit_breaker_open_time:
            elapsed = time.time() - self.circuit_breaker_open_time
            if elapsed >= self.CIRCUIT_BREAKER_TIMEOUT:
                # Attempt to close circuit breaker
                logger.info('Circuit breaker timeout elapsed, attempting to close')
                self.circuit_breaker_open = False
                self.circuit_breaker_open_time = None
                self.circuit_breaker_failures = 0
                return False
        
        return True
    
    def _open_circuit_breaker(self):
        """Open the circuit breaker."""
        self.circuit_breaker_open = True
        self.circuit_breaker_open_time = time.time()
        
        logger.warning(
            'Circuit breaker opened',
            extra={
                'extra_fields': {
                    'failures': self.circuit_breaker_failures,
                    'timeout': self.CIRCUIT_BREAKER_TIMEOUT
                }
            }
        )
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get usage tracker statistics.
        
        Returns:
            Dictionary with statistics
        """
        return {
            'events_recorded': self.events_recorded,
            'events_flushed': self.events_flushed,
            'events_dropped': self.events_dropped,
            'buffer_size': len(self.buffer),
            'circuit_breaker_open': self.circuit_breaker_open,
            'circuit_breaker_failures': self.circuit_breaker_failures
        }

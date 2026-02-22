"""Rate Limiter for enforcing API usage limits."""
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
from enum import Enum
import time

from app.redis_client import get_redis
from app.services.tier_config_manager import TierConfigManager
from app.logging_config import get_logger

logger = get_logger(__name__)


class TimeWindow(str, Enum):
    """Time window types for rate limiting."""
    SECOND = 'second'
    MINUTE = 'minute'
    HOUR = 'hour'
    DAY = 'day'
    BILLING_PERIOD = 'billing_period'


class RateLimitInfo:
    """Information about a specific rate limit."""
    
    def __init__(
        self,
        window: TimeWindow,
        limit: int,
        remaining: int,
        reset_at: datetime
    ):
        """
        Initialize rate limit info.
        
        Args:
            window: Time window type
            limit: Maximum requests allowed
            remaining: Remaining requests in window
            reset_at: When the window resets
        """
        self.window = window
        self.limit = limit
        self.remaining = remaining
        self.reset_at = reset_at
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        return {
            'window': self.window.value,
            'limit': self.limit,
            'remaining': self.remaining,
            'reset_at': self.reset_at.isoformat()
        }


class RateLimitResult:
    """Result of a rate limit check."""
    
    def __init__(
        self,
        allowed: bool,
        limits: List[RateLimitInfo],
        retry_after: Optional[int] = None
    ):
        """
        Initialize rate limit result.
        
        Args:
            allowed: Whether the request is allowed
            limits: List of rate limit info for all windows
            retry_after: Seconds until next available slot (if denied)
        """
        self.allowed = allowed
        self.limits = limits
        self.retry_after = retry_after
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary representation."""
        result = {
            'allowed': self.allowed,
            'limits': [limit.to_dict() for limit in self.limits]
        }
        if self.retry_after is not None:
            result['retry_after'] = self.retry_after
        return result


class UsageSnapshot:
    """Snapshot of current usage across all time windows."""
    
    def __init__(
        self,
        per_second: int = 0,
        per_minute: int = 0,
        per_hour: int = 0,
        per_day: int = 0,
        billing_period: int = 0
    ):
        """
        Initialize usage snapshot.
        
        Args:
            per_second: Current usage in second window
            per_minute: Current usage in minute window
            per_hour: Current usage in hour window
            per_day: Current usage in day window
            billing_period: Current usage in billing period
        """
        self.per_second = per_second
        self.per_minute = per_minute
        self.per_hour = per_hour
        self.per_day = per_day
        self.billing_period = billing_period
    
    def to_dict(self) -> Dict[str, int]:
        """Convert to dictionary representation."""
        return {
            'per_second': self.per_second,
            'per_minute': self.per_minute,
            'per_hour': self.per_hour,
            'per_day': self.per_day,
            'billing_period': self.billing_period
        }


class RateLimiter:
    """
    Rate limiter using sliding window counter algorithm.
    
    Tracks usage across multiple time windows (second, minute, hour, day, billing period)
    and enforces configurable limits per tier.
    """
    
    # Redis key prefix
    KEY_PREFIX = "ratelimit"
    
    # TTL for each window type (with grace period)
    WINDOW_TTL = {
        TimeWindow.SECOND: 2,           # 2 seconds
        TimeWindow.MINUTE: 120,         # 2 minutes
        TimeWindow.HOUR: 7200,          # 2 hours
        TimeWindow.DAY: 172800,         # 2 days
        TimeWindow.BILLING_PERIOD: 7776000  # 90 days
    }
    
    # Window duration in seconds
    WINDOW_DURATION = {
        TimeWindow.SECOND: 1,
        TimeWindow.MINUTE: 60,
        TimeWindow.HOUR: 3600,
        TimeWindow.DAY: 86400,
        TimeWindow.BILLING_PERIOD: 2592000  # 30 days (default)
    }
    
    def __init__(self, tier_manager: TierConfigManager):
        """
        Initialize Rate Limiter.
        
        Args:
            tier_manager: Tier configuration manager for retrieving limits
        """
        self.redis = get_redis()
        self.tier_manager = tier_manager
    
    def check_limit(
        self,
        api_key_id: str,
        tier_id: str,
        timestamp: Optional[datetime] = None
    ) -> RateLimitResult:
        """
        Check if a request is within rate limits.
        
        Evaluates usage against all applicable time windows for the tier.
        If any limit is exceeded, denies the request.
        
        Args:
            api_key_id: ID of the API key making the request
            tier_id: ID of the tier to check limits against
            timestamp: Timestamp of the request (defaults to now)
        
        Returns:
            RateLimitResult with allowed status and limit info
            
        Requirements: 3.1, 3.2
        """
        if timestamp is None:
            timestamp = datetime.utcnow()
        
        # Get tier configuration
        tier = self.tier_manager.get_tier(tier_id)
        if not tier:
            raise ValueError(f"Tier {tier_id} not found")
        
        # Build list of applicable limits
        applicable_limits = []
        if tier.limit_per_second is not None:
            applicable_limits.append((TimeWindow.SECOND, tier.limit_per_second))
        if tier.limit_per_minute is not None:
            applicable_limits.append((TimeWindow.MINUTE, tier.limit_per_minute))
        if tier.limit_per_hour is not None:
            applicable_limits.append((TimeWindow.HOUR, tier.limit_per_hour))
        if tier.limit_per_day is not None:
            applicable_limits.append((TimeWindow.DAY, tier.limit_per_day))
        
        # Always check billing period quota
        applicable_limits.append((TimeWindow.BILLING_PERIOD, tier.quota_per_billing_period))
        
        # Check all limits using Redis pipelining
        limit_infos = []
        allowed = True
        earliest_reset = None
        
        # Use pipeline for efficiency
        pipe = self.redis.pipeline()
        
        # Get current counts for all windows
        redis_keys = []
        for window, limit in applicable_limits:
            redis_key = self._get_redis_key(api_key_id, window, timestamp)
            redis_keys.append((redis_key, window, limit))
            pipe.get(redis_key)
        
        # Execute pipeline to get all counts
        counts = pipe.execute()
        
        # Evaluate each limit
        for i, (redis_key, window, limit) in enumerate(redis_keys):
            current_count = int(counts[i]) if counts[i] else 0
            remaining = max(0, limit - current_count)
            
            # Calculate reset time
            reset_at = self._get_window_reset_time(window, timestamp)
            
            # Check if limit exceeded
            if current_count >= limit:
                allowed = False
                if earliest_reset is None or reset_at < earliest_reset:
                    earliest_reset = reset_at
            
            limit_infos.append(RateLimitInfo(
                window=window,
                limit=limit,
                remaining=remaining,
                reset_at=reset_at
            ))
        
        # Calculate retry-after if denied
        retry_after = None
        if not allowed and earliest_reset:
            retry_after = max(1, int((earliest_reset - timestamp).total_seconds()))
        
        logger.debug(
            'Rate limit check',
            extra={
                'extra_fields': {
                    'api_key_id': api_key_id,
                    'tier_id': tier_id,
                    'allowed': allowed,
                    'retry_after': retry_after
                }
            }
        )
        
        return RateLimitResult(
            allowed=allowed,
            limits=limit_infos,
            retry_after=retry_after
        )
    
    def increment_usage(
        self,
        api_key_id: str,
        tier_id: str,
        timestamp: Optional[datetime] = None
    ) -> bool:
        """
        Increment usage counters for all time windows.
        
        Should be called after a request is allowed to proceed.
        
        Args:
            api_key_id: ID of the API key
            tier_id: ID of the tier
            timestamp: Timestamp of the request (defaults to now)
        
        Returns:
            True if increment succeeded
            
        Requirements: 3.3
        """
        if timestamp is None:
            timestamp = datetime.utcnow()
        
        # Get tier configuration
        tier = self.tier_manager.get_tier(tier_id)
        if not tier:
            raise ValueError(f"Tier {tier_id} not found")
        
        # Determine which windows to increment
        windows_to_increment = []
        if tier.limit_per_second is not None:
            windows_to_increment.append(TimeWindow.SECOND)
        if tier.limit_per_minute is not None:
            windows_to_increment.append(TimeWindow.MINUTE)
        if tier.limit_per_hour is not None:
            windows_to_increment.append(TimeWindow.HOUR)
        if tier.limit_per_day is not None:
            windows_to_increment.append(TimeWindow.DAY)
        
        # Always increment billing period
        windows_to_increment.append(TimeWindow.BILLING_PERIOD)
        
        # Use pipeline for atomic increment
        pipe = self.redis.pipeline()
        
        for window in windows_to_increment:
            redis_key = self._get_redis_key(api_key_id, window, timestamp)
            ttl = self.WINDOW_TTL[window]
            
            # Increment counter
            pipe.incr(redis_key)
            # Set expiration (only if key is new)
            pipe.expire(redis_key, ttl)
        
        # Execute pipeline
        pipe.execute()
        
        logger.debug(
            'Usage incremented',
            extra={
                'extra_fields': {
                    'api_key_id': api_key_id,
                    'tier_id': tier_id,
                    'windows': [w.value for w in windows_to_increment]
                }
            }
        )
        
        return True
    
    def get_current_usage(
        self,
        api_key_id: str,
        tier_id: str,
        timestamp: Optional[datetime] = None
    ) -> UsageSnapshot:
        """
        Get current usage across all time windows.
        
        Args:
            api_key_id: ID of the API key
            tier_id: ID of the tier
            timestamp: Timestamp for window calculation (defaults to now)
        
        Returns:
            UsageSnapshot with current counts
        """
        if timestamp is None:
            timestamp = datetime.utcnow()
        
        # Get tier to determine which windows are configured
        tier = self.tier_manager.get_tier(tier_id)
        if not tier:
            raise ValueError(f"Tier {tier_id} not found")
        
        # Use pipeline to get all counts
        pipe = self.redis.pipeline()
        
        windows = [
            TimeWindow.SECOND,
            TimeWindow.MINUTE,
            TimeWindow.HOUR,
            TimeWindow.DAY,
            TimeWindow.BILLING_PERIOD
        ]
        
        for window in windows:
            redis_key = self._get_redis_key(api_key_id, window, timestamp)
            pipe.get(redis_key)
        
        counts = pipe.execute()
        
        return UsageSnapshot(
            per_second=int(counts[0]) if counts[0] else 0,
            per_minute=int(counts[1]) if counts[1] else 0,
            per_hour=int(counts[2]) if counts[2] else 0,
            per_day=int(counts[3]) if counts[3] else 0,
            billing_period=int(counts[4]) if counts[4] else 0
        )
    
    def reset_usage(
        self,
        api_key_id: str,
        window: Optional[TimeWindow] = None,
        timestamp: Optional[datetime] = None
    ):
        """
        Reset usage counters for testing purposes.
        
        In production, counters reset automatically via Redis TTL.
        
        Args:
            api_key_id: ID of the API key
            window: Specific window to reset (None = all windows)
            timestamp: Timestamp for window calculation (defaults to now)
            
        Requirements: 3.5
        """
        if timestamp is None:
            timestamp = datetime.utcnow()
        
        windows_to_reset = [window] if window else list(TimeWindow)
        
        for w in windows_to_reset:
            redis_key = self._get_redis_key(api_key_id, w, timestamp)
            self.redis.delete(redis_key)
        
        logger.info(
            'Usage counters reset',
            extra={
                'extra_fields': {
                    'api_key_id': api_key_id,
                    'windows': [w.value for w in windows_to_reset]
                }
            }
        )
    
    def _get_redis_key(
        self,
        api_key_id: str,
        window: TimeWindow,
        timestamp: datetime
    ) -> str:
        """
        Generate Redis key for a specific time window.
        
        Format: ratelimit:{api_key_id}:{window}:{window_start}
        
        Args:
            api_key_id: ID of the API key
            window: Time window type
            timestamp: Current timestamp
        
        Returns:
            Redis key string
        """
        window_start = self._get_window_start(window, timestamp)
        return f"{self.KEY_PREFIX}:{api_key_id}:{window.value}:{window_start}"
    
    def _get_window_start(self, window: TimeWindow, timestamp: datetime) -> int:
        """
        Calculate the start of the current time window.
        
        Args:
            window: Time window type
            timestamp: Current timestamp
        
        Returns:
            Unix timestamp of window start
        """
        ts = int(timestamp.timestamp())
        
        if window == TimeWindow.SECOND:
            # Round down to current second
            return ts
        elif window == TimeWindow.MINUTE:
            # Round down to current minute
            return ts - (ts % 60)
        elif window == TimeWindow.HOUR:
            # Round down to current hour
            return ts - (ts % 3600)
        elif window == TimeWindow.DAY:
            # Round down to current day (UTC)
            dt = datetime.utcfromtimestamp(ts)
            day_start = datetime(dt.year, dt.month, dt.day)
            return int(day_start.timestamp())
        elif window == TimeWindow.BILLING_PERIOD:
            # Round down to current month (simplified)
            dt = datetime.utcfromtimestamp(ts)
            month_start = datetime(dt.year, dt.month, 1)
            return int(month_start.timestamp())
        
        return ts
    
    def _get_window_reset_time(
        self,
        window: TimeWindow,
        timestamp: datetime
    ) -> datetime:
        """
        Calculate when the current time window resets.
        
        Args:
            window: Time window type
            timestamp: Current timestamp
        
        Returns:
            Datetime when window resets
        """
        window_start = self._get_window_start(window, timestamp)
        window_start_dt = datetime.utcfromtimestamp(window_start)
        
        if window == TimeWindow.SECOND:
            return window_start_dt + timedelta(seconds=1)
        elif window == TimeWindow.MINUTE:
            return window_start_dt + timedelta(minutes=1)
        elif window == TimeWindow.HOUR:
            return window_start_dt + timedelta(hours=1)
        elif window == TimeWindow.DAY:
            return window_start_dt + timedelta(days=1)
        elif window == TimeWindow.BILLING_PERIOD:
            # Next month (simplified)
            if window_start_dt.month == 12:
                return datetime(window_start_dt.year + 1, 1, 1)
            else:
                return datetime(window_start_dt.year, window_start_dt.month + 1, 1)
        
        return window_start_dt

"""Unit tests for Rate Limiter."""
import pytest
from datetime import datetime, timedelta
import time

from app.services.rate_limiter import RateLimiter, TimeWindow
from app.services.tier_config_manager import TierConfigManager


@pytest.fixture
def tier_manager(db_session, redis_client):
    """Create a TierConfigManager instance."""
    return TierConfigManager(db_session)


@pytest.fixture
def rate_limiter(tier_manager, redis_client):
    """Create a RateLimiter instance."""
    return RateLimiter(tier_manager)


@pytest.fixture
def test_tier(tier_manager):
    """Create a test tier with limits."""
    return tier_manager.create_tier(
        tier_id='test-tier',
        name='Test Tier',
        limit_per_second=2,
        limit_per_minute=10,
        limit_per_hour=100,
        limit_per_day=1000,
        quota_per_billing_period=10000,
        billing_period_days=30,
        price_cents=0
    )


class TestRateLimitChecking:
    """Test rate limit checking functionality."""
    
    def test_check_limit_allows_request_under_limit(self, rate_limiter, test_tier):
        """Test that requests under limit are allowed."""
        result = rate_limiter.check_limit(
            api_key_id='test-key-1',
            tier_id=test_tier.id
        )
        
        assert result.allowed is True
        assert len(result.limits) == 5  # second, minute, hour, day, billing_period
        assert result.retry_after is None
    
    def test_check_limit_denies_request_over_limit(self, rate_limiter, test_tier):
        """Test that requests over limit are denied."""
        api_key_id = 'test-key-2'
        
        # Exhaust the per-second limit (2 requests)
        for i in range(2):
            rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Next check should deny
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        
        assert result.allowed is False
        assert result.retry_after is not None
        assert result.retry_after > 0
    
    def test_check_limit_evaluates_all_windows(self, rate_limiter, test_tier):
        """Test that all configured time windows are evaluated."""
        result = rate_limiter.check_limit(
            api_key_id='test-key-3',
            tier_id=test_tier.id
        )
        
        # Should have limits for: second, minute, hour, day, billing_period
        assert len(result.limits) == 5
        
        window_types = {limit.window for limit in result.limits}
        assert TimeWindow.SECOND in window_types
        assert TimeWindow.MINUTE in window_types
        assert TimeWindow.HOUR in window_types
        assert TimeWindow.DAY in window_types
        assert TimeWindow.BILLING_PERIOD in window_types
    
    def test_check_limit_with_invalid_tier(self, rate_limiter):
        """Test that checking with invalid tier raises error."""
        with pytest.raises(ValueError, match="Tier .* not found"):
            rate_limiter.check_limit(
                api_key_id='test-key',
                tier_id='nonexistent'
            )
    
    def test_check_limit_returns_correct_remaining_count(self, rate_limiter, test_tier):
        """Test that remaining count is calculated correctly."""
        api_key_id = 'test-key-4'
        
        # Use 1 request
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Check limit
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        
        # Find the per-second limit info
        second_limit = next(l for l in result.limits if l.window == TimeWindow.SECOND)
        
        assert second_limit.limit == 2
        assert second_limit.remaining == 1  # 2 - 1 = 1


class TestUsageIncrement:
    """Test usage increment functionality."""
    
    def test_increment_usage_increases_counter(self, rate_limiter, test_tier):
        """Test that increment increases the usage counter."""
        api_key_id = 'test-key-5'
        
        # Get initial usage
        usage_before = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage_before.per_minute == 0
        
        # Increment
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Get usage after
        usage_after = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage_after.per_minute == 1
    
    def test_increment_usage_increments_all_windows(self, rate_limiter, test_tier):
        """Test that increment affects all configured windows."""
        api_key_id = 'test-key-6'
        
        # Increment once
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Check all windows
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        
        assert usage.per_second == 1
        assert usage.per_minute == 1
        assert usage.per_hour == 1
        assert usage.per_day == 1
        assert usage.billing_period == 1
    
    def test_increment_usage_multiple_times(self, rate_limiter, test_tier):
        """Test multiple increments accumulate correctly."""
        api_key_id = 'test-key-7'
        
        # Increment 5 times
        for i in range(5):
            rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Check usage
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage.per_minute == 5
    
    def test_increment_usage_with_invalid_tier(self, rate_limiter):
        """Test that incrementing with invalid tier raises error."""
        with pytest.raises(ValueError, match="Tier .* not found"):
            rate_limiter.increment_usage(
                api_key_id='test-key',
                tier_id='nonexistent'
            )


class TestTimeWindowIndependence:
    """Test that time windows operate independently."""
    
    def test_windows_have_independent_counters(self, rate_limiter, test_tier):
        """Test that each window maintains its own counter."""
        api_key_id = 'test-key-8'
        
        # Increment usage
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Get usage
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        
        # All windows should have count of 1
        assert usage.per_second == 1
        assert usage.per_minute == 1
        assert usage.per_hour == 1
        assert usage.per_day == 1
    
    def test_exceeding_one_limit_does_not_affect_others(self, rate_limiter, test_tier):
        """Test that exceeding one limit doesn't affect other window counters."""
        api_key_id = 'test-key-9'
        
        # Exhaust per-second limit (2 requests)
        for i in range(2):
            rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Check limits
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        
        # Request should be denied due to per-second limit
        assert result.allowed is False
        
        # But other windows should still have remaining capacity
        minute_limit = next(l for l in result.limits if l.window == TimeWindow.MINUTE)
        assert minute_limit.remaining == 8  # 10 - 2 = 8


class TestUsageReset:
    """Test usage counter reset functionality."""
    
    def test_reset_usage_clears_counter(self, rate_limiter, test_tier):
        """Test that reset clears the usage counter."""
        api_key_id = 'test-key-10'
        
        # Increment usage
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Verify usage
        usage_before = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage_before.per_minute > 0
        
        # Reset
        rate_limiter.reset_usage(api_key_id, TimeWindow.MINUTE)
        
        # Verify reset
        usage_after = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage_after.per_minute == 0
    
    def test_reset_usage_all_windows(self, rate_limiter, test_tier):
        """Test that reset without window parameter clears all windows."""
        api_key_id = 'test-key-11'
        
        # Increment usage
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Reset all
        rate_limiter.reset_usage(api_key_id)
        
        # Verify all windows reset
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage.per_second == 0
        assert usage.per_minute == 0
        assert usage.per_hour == 0
        assert usage.per_day == 0
        assert usage.billing_period == 0
    
    def test_reset_usage_specific_window_only(self, rate_limiter, test_tier):
        """Test that resetting specific window doesn't affect others."""
        api_key_id = 'test-key-12'
        
        # Increment usage
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Reset only minute window
        rate_limiter.reset_usage(api_key_id, TimeWindow.MINUTE)
        
        # Verify minute is reset but others are not
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        assert usage.per_minute == 0
        assert usage.per_second == 1  # Not reset
        assert usage.per_hour == 1    # Not reset


class TestRateLimitEdgeCases:
    """Test edge cases in rate limiting."""
    
    def test_request_exactly_at_limit_boundary(self, rate_limiter, test_tier):
        """Test request exactly at the limit boundary is allowed."""
        api_key_id = 'test-key-13'
        
        # Use limit - 1 requests (per-second limit is 2)
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Next request should be allowed (exactly at boundary)
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        assert result.allowed is True
        
        # Increment to reach limit
        rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Now at limit, next check should deny
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        assert result.allowed is False
    
    def test_request_immediately_after_limit_exceeded(self, rate_limiter, test_tier):
        """Test that request immediately after limit is denied."""
        api_key_id = 'test-key-14'
        
        # Exhaust limit
        for i in range(2):
            rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Immediate next request should be denied
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        assert result.allowed is False
        assert result.retry_after is not None
    
    def test_zero_usage_returns_full_remaining(self, rate_limiter, test_tier):
        """Test that zero usage returns full remaining quota."""
        api_key_id = 'test-key-15'
        
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        
        # All limits should show full remaining
        for limit_info in result.limits:
            assert limit_info.remaining == limit_info.limit


class TestRetryAfterCalculation:
    """Test retry-after time calculation."""
    
    def test_retry_after_is_positive(self, rate_limiter, test_tier):
        """Test that retry-after is always positive when denied."""
        api_key_id = 'test-key-16'
        
        # Exhaust limit
        for i in range(2):
            rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Check limit
        result = rate_limiter.check_limit(api_key_id, test_tier.id)
        
        assert result.allowed is False
        assert result.retry_after is not None
        assert result.retry_after > 0
    
    def test_retry_after_not_set_when_allowed(self, rate_limiter, test_tier):
        """Test that retry-after is None when request is allowed."""
        result = rate_limiter.check_limit(
            api_key_id='test-key-17',
            tier_id=test_tier.id
        )
        
        assert result.allowed is True
        assert result.retry_after is None


class TestCurrentUsageSnapshot:
    """Test current usage snapshot functionality."""
    
    def test_get_current_usage_returns_all_windows(self, rate_limiter, test_tier):
        """Test that usage snapshot includes all windows."""
        api_key_id = 'test-key-18'
        
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        
        assert hasattr(usage, 'per_second')
        assert hasattr(usage, 'per_minute')
        assert hasattr(usage, 'per_hour')
        assert hasattr(usage, 'per_day')
        assert hasattr(usage, 'billing_period')
    
    def test_get_current_usage_reflects_increments(self, rate_limiter, test_tier):
        """Test that usage snapshot reflects actual usage."""
        api_key_id = 'test-key-19'
        
        # Increment 3 times
        for i in range(3):
            rate_limiter.increment_usage(api_key_id, test_tier.id)
        
        # Get usage
        usage = rate_limiter.get_current_usage(api_key_id, test_tier.id)
        
        assert usage.per_minute == 3
        assert usage.per_hour == 3
    
    def test_get_current_usage_with_invalid_tier(self, rate_limiter):
        """Test that getting usage with invalid tier raises error."""
        with pytest.raises(ValueError, match="Tier .* not found"):
            rate_limiter.get_current_usage(
                api_key_id='test-key',
                tier_id='nonexistent'
            )


class TestRedisKeyGeneration:
    """Test Redis key generation."""
    
    def test_redis_keys_are_unique_per_window(self, rate_limiter):
        """Test that different windows generate different Redis keys."""
        api_key_id = 'test-key-20'
        timestamp = datetime.utcnow()
        
        key_second = rate_limiter._get_redis_key(api_key_id, TimeWindow.SECOND, timestamp)
        key_minute = rate_limiter._get_redis_key(api_key_id, TimeWindow.MINUTE, timestamp)
        key_hour = rate_limiter._get_redis_key(api_key_id, TimeWindow.HOUR, timestamp)
        
        # All keys should be different
        assert key_second != key_minute
        assert key_minute != key_hour
        assert key_second != key_hour
    
    def test_redis_keys_include_window_start(self, rate_limiter):
        """Test that Redis keys include window start timestamp."""
        api_key_id = 'test-key-21'
        timestamp = datetime.utcnow()
        
        key = rate_limiter._get_redis_key(api_key_id, TimeWindow.MINUTE, timestamp)
        
        # Key should contain api_key_id and window type
        assert api_key_id in key
        assert 'minute' in key
        assert 'ratelimit' in key


class TestTierWithPartialLimits:
    """Test rate limiting with tiers that have only some limits configured."""
    
    def test_tier_with_only_minute_limit(self, tier_manager, rate_limiter):
        """Test tier with only per-minute limit configured."""
        tier = tier_manager.create_tier(
            tier_id='minute-only',
            name='Minute Only',
            limit_per_minute=50,
            quota_per_billing_period=10000
        )
        
        result = rate_limiter.check_limit(
            api_key_id='test-key-22',
            tier_id=tier.id
        )
        
        # Should have minute and billing_period limits only
        assert result.allowed is True
        assert len(result.limits) == 2
        
        window_types = {limit.window for limit in result.limits}
        assert TimeWindow.MINUTE in window_types
        assert TimeWindow.BILLING_PERIOD in window_types
    
    def test_tier_with_no_short_term_limits(self, tier_manager, rate_limiter):
        """Test tier with only billing period quota."""
        tier = tier_manager.create_tier(
            tier_id='quota-only',
            name='Quota Only',
            quota_per_billing_period=100000
        )
        
        result = rate_limiter.check_limit(
            api_key_id='test-key-23',
            tier_id=tier.id
        )
        
        # Should have only billing_period limit
        assert result.allowed is True
        assert len(result.limits) == 1
        assert result.limits[0].window == TimeWindow.BILLING_PERIOD

"""Tests for Alert Engine component."""
import pytest
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock
import json

from app.services.alert_engine import AlertEngine, Alert, AlertSeverity, AlertType
from app.services.tier_config_manager import TierConfigManager
from tests.conftest import TestTier, TestUser


@pytest.fixture
def tier_manager(db_session, redis_client):
    """Create a tier manager for testing."""
    # Create test tier
    tier = TestTier(
        id='test-tier',
        name='Test Tier',
        limit_per_second=10,
        limit_per_minute=100,
        limit_per_hour=1000,
        limit_per_day=10000,
        quota_per_billing_period=100000,
        billing_period_days=30,
        price_cents=1000,
        features=[]
    )
    db_session.add(tier)
    db_session.commit()
    
    return TierConfigManager(db_session)


@pytest.fixture
def alert_engine(tier_manager, redis_client, monkeypatch):
    """Create an alert engine for testing."""
    # Mock get_redis in alert_engine module
    import app.services.alert_engine
    monkeypatch.setattr(app.services.alert_engine, 'get_redis', lambda: redis_client)
    
    return AlertEngine(tier_manager)


class TestThresholdEvaluation:
    """Tests for threshold evaluation (Task 9.1)."""
    
    def test_no_alerts_when_usage_below_warning_threshold(self, alert_engine):
        """Test that no alerts are generated when usage is below 80%."""
        current_usage = {
            'second': 5,      # 50% of 10
            'minute': 50,     # 50% of 100
            'hour': 500,      # 50% of 1000
            'day': 5000       # 50% of 10000
        }
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key',
            user_id='test-user',
            tier_id='test-tier',
            current_usage=current_usage
        )
        
        assert len(alerts) == 0
    
    def test_warning_alert_at_80_percent(self, alert_engine):
        """Test that warning alerts are generated at 80% threshold."""
        current_usage = {
            'second': 8,      # 80% of 10
            'minute': 80,     # 80% of 100
            'hour': 800,      # 80% of 1000
            'day': 8000       # 80% of 10000
        }
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key',
            user_id='test-user',
            tier_id='test-tier',
            current_usage=current_usage
        )
        
        # Should have 4 warning alerts (one per window)
        assert len(alerts) == 4
        
        for alert in alerts:
            assert alert.severity == AlertSeverity.WARNING
            assert alert.type == AlertType.APPROACHING_LIMIT
            assert 'Warning' in alert.message
            assert alert.api_key_id == 'test-key'
            assert alert.user_id == 'test-user'
    
    def test_critical_alert_at_95_percent(self, alert_engine):
        """Test that critical alerts are generated at 95% threshold."""
        current_usage = {
            'minute': 95      # 95% of 100
        }
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key',
            user_id='test-user',
            tier_id='test-tier',
            current_usage=current_usage
        )
        
        assert len(alerts) == 1
        alert = alerts[0]
        
        assert alert.severity == AlertSeverity.CRITICAL
        assert alert.type == AlertType.APPROACHING_LIMIT
        assert 'Critical' in alert.message
        assert alert.window == 'minute'
        assert alert.current_value == 95
        assert alert.threshold == 95.0  # 95% of 100
    
    def test_limit_exceeded_alert(self, alert_engine):
        """Test that limit exceeded alerts are generated when usage >= limit."""
        current_usage = {
            'minute': 100,    # 100% of 100
            'hour': 1001      # Over limit
        }
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key',
            user_id='test-user',
            tier_id='test-tier',
            current_usage=current_usage
        )
        
        assert len(alerts) == 2
        
        for alert in alerts:
            assert alert.severity == AlertSeverity.CRITICAL
            assert alert.type == AlertType.LIMIT_EXCEEDED
            assert 'exceeded' in alert.message.lower()
            assert alert.current_value >= alert.threshold
    
    def test_multiple_thresholds_same_window(self, alert_engine):
        """Test that only the highest threshold alert is generated per window."""
        # At 96%, should only get critical alert, not warning
        current_usage = {
            'minute': 96
        }
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key',
            user_id='test-user',
            tier_id='test-tier',
            current_usage=current_usage
        )
        
        assert len(alerts) == 1
        assert alerts[0].severity == AlertSeverity.CRITICAL
        assert alerts[0].type == AlertType.APPROACHING_LIMIT
    
    def test_alert_includes_all_required_fields(self, alert_engine):
        """Test that alerts contain all required fields."""
        current_usage = {'minute': 85}
        timestamp = datetime(2024, 1, 1, 12, 0, 0)
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key-123',
            user_id='test-user-456',
            tier_id='test-tier',
            current_usage=current_usage,
            timestamp=timestamp
        )
        
        assert len(alerts) == 1
        alert = alerts[0]
        
        assert alert.id is not None
        assert alert.api_key_id == 'test-key-123'
        assert alert.user_id == 'test-user-456'
        assert alert.severity in [AlertSeverity.WARNING, AlertSeverity.CRITICAL, AlertSeverity.INFO]
        assert alert.type in [AlertType.APPROACHING_LIMIT, AlertType.LIMIT_EXCEEDED, AlertType.QUOTA_WARNING]
        assert alert.message != ''
        assert alert.threshold > 0
        assert alert.current_value == 85
        assert alert.timestamp == timestamp
        assert alert.window == 'minute'
    
    def test_no_alerts_for_windows_without_limits(self, alert_engine, db_session):
        """Test that no alerts are generated for windows without configured limits."""
        # Create tier with only minute limit
        tier = TestTier(
            id='limited-tier',
            name='Limited Tier',
            limit_per_second=None,
            limit_per_minute=100,
            limit_per_hour=None,
            limit_per_day=None,
            quota_per_billing_period=100000,
            billing_period_days=30,
            price_cents=0,
            features=[]
        )
        db_session.add(tier)
        db_session.commit()
        
        current_usage = {
            'second': 1000,   # No limit configured
            'minute': 85,     # 85% of 100
            'hour': 5000,     # No limit configured
            'day': 50000      # No limit configured
        }
        
        alerts = alert_engine.evaluate_thresholds(
            api_key_id='test-key',
            user_id='test-user',
            tier_id='limited-tier',
            current_usage=current_usage
        )
        
        # Should only have alert for minute window
        assert len(alerts) == 1
        assert alerts[0].window == 'minute'


class TestAlertDeduplication:
    """Tests for alert deduplication (Task 9.3)."""
    
    def test_is_duplicate_alert_returns_false_for_new_alert(self, alert_engine):
        """Test that new alerts are not marked as duplicates."""
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        is_duplicate = alert_engine.is_duplicate_alert(alert)
        
        assert is_duplicate is False
    
    def test_is_duplicate_alert_returns_true_after_marking_sent(self, alert_engine):
        """Test that alerts are marked as duplicates after being sent."""
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        # Mark as sent
        alert_engine.mark_alert_sent(alert)
        
        # Check if duplicate
        is_duplicate = alert_engine.is_duplicate_alert(alert)
        
        assert is_duplicate is True
    
    def test_deduplication_key_includes_type_and_window(self, alert_engine):
        """Test that deduplication considers alert type and window."""
        base_alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        # Mark first alert as sent
        alert_engine.mark_alert_sent(base_alert)
        
        # Different window - should not be duplicate
        different_window = Alert(
            id='alert-2',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='hour'
        )
        
        assert alert_engine.is_duplicate_alert(different_window) is False
        
        # Different type - should not be duplicate
        different_type = Alert(
            id='alert-3',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.CRITICAL,
            type=AlertType.LIMIT_EXCEEDED,
            message='Test alert',
            threshold=100,
            current_value=101,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        assert alert_engine.is_duplicate_alert(different_type) is False
    
    def test_deduplication_ttl_is_5_minutes(self, alert_engine, redis_client):
        """Test that deduplication TTL is set to 5 minutes (300 seconds)."""
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        alert_engine.mark_alert_sent(alert)
        
        # Check TTL in Redis
        dedup_key = f"{alert_engine.DEDUP_KEY_PREFIX}:{alert.type.value}:{alert.api_key_id}:{alert.window}"
        ttl = redis_client.ttl(dedup_key)
        
        # TTL should be approximately 300 seconds (allow small variance)
        assert 295 <= ttl <= 300


class TestNotificationDelivery:
    """Tests for notification delivery (Task 9.5)."""
    
    def test_send_alert_skips_duplicates(self, alert_engine):
        """Test that duplicate alerts are not sent."""
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        # Send alert first time
        with patch('app.services.alert_engine.get_config_session') as mock_session:
            mock_session.return_value.__enter__.return_value.query.return_value.filter.return_value.all.return_value = []
            alert_engine.send_alert(alert)
        
        # Try to send again - should be skipped
        with patch('app.services.alert_engine.get_config_session') as mock_session:
            mock_query = mock_session.return_value.__enter__.return_value.query
            alert_engine.send_alert(alert)
            
            # Query should not be called for duplicate
            mock_query.assert_not_called()
    
    def test_store_dashboard_alert(self, alert_engine, redis_client):
        """Test that alerts are stored in Redis for dashboard display."""
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Test alert',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        alert_engine._store_dashboard_alert(alert)
        
        # Check Redis
        dashboard_key = f"{alert_engine.DASHBOARD_ALERT_KEY_PREFIX}:{alert.user_id}"
        stored_alerts = redis_client.lrange(dashboard_key, 0, -1)
        
        assert len(stored_alerts) == 1
        stored_alert = json.loads(stored_alerts[0])
        assert stored_alert['id'] == 'alert-1'
        assert stored_alert['message'] == 'Test alert'
    
    def test_dashboard_alerts_limited_to_100(self, alert_engine, redis_client):
        """Test that dashboard only keeps last 100 alerts."""
        # Store 150 alerts
        for i in range(150):
            alert = Alert(
                id=f'alert-{i}',
                api_key_id='test-key',
                user_id='test-user',
                severity=AlertSeverity.WARNING,
                type=AlertType.APPROACHING_LIMIT,
                message=f'Test alert {i}',
                threshold=80,
                current_value=85,
                timestamp=datetime.utcnow(),
                window='minute'
            )
            alert_engine._store_dashboard_alert(alert)
        
        # Check that only 100 are kept
        dashboard_key = f"{alert_engine.DASHBOARD_ALERT_KEY_PREFIX}:test-user"
        count = redis_client.llen(dashboard_key)
        
        assert count == 100
    
    def test_get_dashboard_alerts(self, alert_engine, redis_client):
        """Test retrieving alerts for dashboard."""
        # Store some alerts
        for i in range(5):
            alert = Alert(
                id=f'alert-{i}',
                api_key_id='test-key',
                user_id='test-user',
                severity=AlertSeverity.WARNING,
                type=AlertType.APPROACHING_LIMIT,
                message=f'Test alert {i}',
                threshold=80,
                current_value=85,
                timestamp=datetime.utcnow(),
                window='minute'
            )
            alert_engine._store_dashboard_alert(alert)
        
        # Retrieve alerts
        alerts = alert_engine.get_dashboard_alerts('test-user', limit=10)
        
        assert len(alerts) == 5
        # Most recent first
        assert alerts[0].id == 'alert-4'
        assert alerts[4].id == 'alert-0'
    
    @patch('app.services.alert_engine.smtplib.SMTP')
    def test_send_email_alert(self, mock_smtp, alert_engine):
        """Test sending email alerts."""
        from app.models.config_models import AlertConfig
        
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.CRITICAL,
            type=AlertType.LIMIT_EXCEEDED,
            message='Rate limit exceeded',
            threshold=100,
            current_value=101,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        config = AlertConfig(
            id='config-1',
            user_id='test-user',
            channel_type='email',
            channel_config={
                'email': 'test@example.com',
                'smtp_host': 'localhost',
                'smtp_port': 587
            },
            enabled=True
        )
        
        # Mock SMTP
        mock_server = MagicMock()
        mock_smtp.return_value.__enter__.return_value = mock_server
        
        alert_engine._send_email_alert(alert, config)
        
        # Verify email was sent
        mock_server.send_message.assert_called_once()
    
    @patch('app.services.alert_engine.requests.post')
    def test_send_webhook_alert_success(self, mock_post, alert_engine):
        """Test sending webhook alerts successfully."""
        from app.models.config_models import AlertConfig
        
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Approaching limit',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        config = AlertConfig(
            id='config-1',
            user_id='test-user',
            channel_type='webhook',
            channel_config={
                'url': 'https://example.com/webhook',
                'max_retries': 3,
                'timeout': 10
            },
            enabled=True
        )
        
        # Mock successful response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response
        
        alert_engine._send_webhook_alert(alert, config)
        
        # Verify webhook was called
        mock_post.assert_called_once()
        call_args = mock_post.call_args
        assert call_args[0][0] == 'https://example.com/webhook'
        assert 'json' in call_args[1]
    
    @patch('app.services.alert_engine.requests.post')
    def test_send_webhook_alert_retry_on_failure(self, mock_post, alert_engine):
        """Test webhook retry logic on failure."""
        from app.models.config_models import AlertConfig
        
        alert = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Approaching limit',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        config = AlertConfig(
            id='config-1',
            user_id='test-user',
            channel_type='webhook',
            channel_config={
                'url': 'https://example.com/webhook',
                'max_retries': 3,
                'timeout': 10
            },
            enabled=True
        )
        
        # Mock failed responses
        import requests
        mock_post.side_effect = requests.exceptions.RequestException('Connection error')
        
        with pytest.raises(Exception, match='Webhook delivery failed'):
            alert_engine._send_webhook_alert(alert, config)
        
        # Should have retried 3 times
        assert mock_post.call_count == 3
    
    def test_email_batching(self, alert_engine, redis_client):
        """Test that emails are batched (max 1 per user per 5 minutes)."""
        from app.models.config_models import AlertConfig
        
        alert1 = Alert(
            id='alert-1',
            api_key_id='test-key',
            user_id='test-user',
            severity=AlertSeverity.WARNING,
            type=AlertType.APPROACHING_LIMIT,
            message='Alert 1',
            threshold=80,
            current_value=85,
            timestamp=datetime.utcnow(),
            window='minute'
        )
        
        config = AlertConfig(
            id='config-1',
            user_id='test-user',
            channel_type='email',
            channel_config={
                'email': 'test@example.com',
                'smtp_host': 'localhost',
                'smtp_port': 587
            },
            enabled=True
        )
        
        with patch('app.services.alert_engine.smtplib.SMTP'):
            # Send first email
            alert_engine._send_email_alert(alert1, config)
            
            # Check batching key exists
            batch_key = f"{alert_engine.EMAIL_BATCH_KEY_PREFIX}:test-user"
            assert redis_client.exists(batch_key)
            
            # Try to send second email - should be batched
            alert2 = Alert(
                id='alert-2',
                api_key_id='test-key',
                user_id='test-user',
                severity=AlertSeverity.WARNING,
                type=AlertType.APPROACHING_LIMIT,
                message='Alert 2',
                threshold=80,
                current_value=90,
                timestamp=datetime.utcnow(),
                window='minute'
            )
            
            with patch('app.services.alert_engine.smtplib.SMTP') as mock_smtp:
                alert_engine._send_email_alert(alert2, config)
                # Should not send (batched)
                mock_smtp.assert_not_called()

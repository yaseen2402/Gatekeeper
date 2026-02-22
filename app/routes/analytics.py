"""Analytics blueprint for dashboard endpoints."""
from flask import Blueprint, jsonify, g, request
from datetime import datetime, timedelta
from typing import Dict, Any, List

from app.middleware import require_api_key, apply_rate_limit
from app.services.rate_limiter import RateLimiter
from app.services.tier_config_manager import TierConfigManager
from app.database import get_config_session, get_metrics_session
from app.models.metrics_models import UsageMetricsMinute, EndpointMetrics
from app.errors import ValidationError
from app.logging_config import get_logger
from sqlalchemy import func
from sqlalchemy import Float

logger = get_logger(__name__)

analytics_bp = Blueprint('analytics', __name__, url_prefix='/api/analytics')


@analytics_bp.route('/current', methods=['GET'])
@require_api_key
def get_current_usage():
    """
    Get current usage for all time windows.
    
    Response:
        {
            "usage": {
                "perSecond": 5,
                "perMinute": 120,
                "perHour": 3500,
                "perDay": 45000,
                "billingPeriod": 850000
            },
            "limits": {
                "perSecond": 10,
                "perMinute": 600,
                "perHour": 10000,
                "perDay": 100000,
                "billingPeriod": 1000000
            },
            "quotaStatus": {
                "percentage": 85.0,
                "remaining": 150000
            }
        }
    
    Requirements: 5.1
    """
    api_key_id = g.api_key_id
    tier_id = g.tier_id
    
    config_session = get_config_session()
    try:
        # Get current usage
        tier_manager = TierConfigManager(config_session)
        rate_limiter = RateLimiter(tier_manager)
        
        usage_snapshot = rate_limiter.get_current_usage(api_key_id, tier_id)
        
        # Get tier limits
        tier = tier_manager.get_tier(tier_id)
        
        # Calculate quota status
        quota_used = usage_snapshot.billing_period
        quota_limit = tier.quota_per_billing_period
        quota_percentage = (quota_used / quota_limit * 100) if quota_limit > 0 else 0
        quota_remaining = max(0, quota_limit - quota_used)
        
        return jsonify({
            'usage': {
                'perSecond': usage_snapshot.per_second,
                'perMinute': usage_snapshot.per_minute,
                'perHour': usage_snapshot.per_hour,
                'perDay': usage_snapshot.per_day,
                'billingPeriod': usage_snapshot.billing_period
            },
            'limits': {
                'perSecond': tier.limit_per_second,
                'perMinute': tier.limit_per_minute,
                'perHour': tier.limit_per_hour,
                'perDay': tier.limit_per_day,
                'billingPeriod': tier.quota_per_billing_period
            },
            'quotaStatus': {
                'percentage': round(quota_percentage, 2),
                'remaining': quota_remaining
            }
        }), 200
        
    finally:
        config_session.close()


@analytics_bp.route('/trends', methods=['GET'])
@require_api_key
def get_usage_trends():
    """
    Get usage trends over time.
    
    Query parameters:
        granularity: 'daily', 'weekly', or 'monthly' (default: 'daily')
        days: Number of days to look back (default: 7, max: 90)
        endpoint: Optional endpoint filter
    
    Response:
        {
            "granularity": "daily",
            "dataPoints": [
                {
                    "timestamp": "2024-01-01T00:00:00Z",
                    "requests": 45000,
                    "successRate": 99.5,
                    "avgResponseTime": 125
                }
            ]
        }
    
    Requirements: 5.2
    """
    api_key_id = g.api_key_id
    
    # Parse query parameters
    granularity = request.args.get('granularity', 'daily')
    days = min(int(request.args.get('days', 7)), 90)
    endpoint_filter = request.args.get('endpoint')
    
    if granularity not in ['daily', 'weekly', 'monthly']:
        raise ValidationError('granularity must be daily, weekly, or monthly')
    
    # Calculate time range
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(days=days)
    
    metrics_session = get_metrics_session()
    try:
        # Query aggregated metrics
        query = metrics_session.query(
            func.date_trunc('day', UsageMetricsMinute.time_bucket).label('date'),
            func.sum(UsageMetricsMinute.total_requests).label('requests'),
            (func.sum(UsageMetricsMinute.successful_requests).cast(Float) / func.sum(UsageMetricsMinute.total_requests) * 100).label('success_rate'),
            func.avg(UsageMetricsMinute.avg_response_time_ms).label('avg_response_time')
        ).filter(
            UsageMetricsMinute.api_key_id == api_key_id,
            UsageMetricsMinute.time_bucket >= start_time,
            UsageMetricsMinute.time_bucket <= end_time
        )
        
        if endpoint_filter:
            query = query.filter(UsageMetricsMinute.endpoint == endpoint_filter)
        
        query = query.group_by('date').order_by('date')
        
        results = query.all()
        
        # Format data points
        data_points = [
            {
                'timestamp': row.date.isoformat(),
                'requests': int(row.requests or 0),
                'successRate': round(float(row.success_rate or 0), 2),
                'avgResponseTime': int(row.avg_response_time or 0)
            }
            for row in results
        ]
        
        return jsonify({
            'granularity': granularity,
            'dataPoints': data_points
        }), 200
        
    finally:
        metrics_session.close()


@analytics_bp.route('/endpoints', methods=['GET'])
@require_api_key
def get_endpoint_breakdown():
    """
    Get usage breakdown by endpoint.
    
    Query parameters:
        days: Number of days to look back (default: 7, max: 90)
    
    Response:
        {
            "endpoints": [
                {
                    "endpoint": "/api/users",
                    "requests": 15000,
                    "successRate": 99.8,
                    "avgResponseTime": 95
                }
            ]
        }
    
    Requirements: 5.3
    """
    api_key_id = g.api_key_id
    
    # Parse query parameters
    days = min(int(request.args.get('days', 7)), 90)
    
    # Calculate time range
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(days=days)
    
    metrics_session = get_metrics_session()
    try:
        # Query endpoint metrics
        results = metrics_session.query(
            EndpointMetrics.endpoint,
            func.sum(EndpointMetrics.request_count).label('requests'),
            (func.sum(EndpointMetrics.success_count).cast(Float) / func.sum(EndpointMetrics.request_count) * 100).label('success_rate'),
            func.avg(EndpointMetrics.avg_response_time_ms).label('avg_response_time')
        ).filter(
            EndpointMetrics.api_key_id == api_key_id,
            EndpointMetrics.time_bucket >= start_time,
            EndpointMetrics.time_bucket <= end_time
        ).group_by(
            EndpointMetrics.endpoint
        ).order_by(
            func.sum(EndpointMetrics.request_count).desc()
        ).all()
        
        # Format endpoint data
        endpoints = [
            {
                'endpoint': row.endpoint,
                'requests': int(row.requests or 0),
                'successRate': round(float(row.success_rate or 0), 2),
                'avgResponseTime': int(row.avg_response_time or 0)
            }
            for row in results
        ]
        
        return jsonify({
            'endpoints': endpoints
        }), 200
        
    finally:
        metrics_session.close()


@analytics_bp.route('/quota', methods=['GET'])
@require_api_key
def get_quota_status():
    """
    Get quota consumption status.
    
    Response:
        {
            "quota": {
                "limit": 1000000,
                "used": 850000,
                "remaining": 150000,
                "percentage": 85.0
            },
            "billingPeriod": {
                "start": "2024-01-01T00:00:00Z",
                "end": "2024-02-01T00:00:00Z",
                "daysRemaining": 15
            },
            "estimatedExhaustion": {
                "date": "2024-01-25T00:00:00Z",
                "daysUntil": 10
            }
        }
    
    Requirements: 5.4
    """
    api_key_id = g.api_key_id
    tier_id = g.tier_id
    
    config_session = get_config_session()
    try:
        # Get current usage and limits
        tier_manager = TierConfigManager(config_session)
        rate_limiter = RateLimiter(tier_manager)
        
        usage_snapshot = rate_limiter.get_current_usage(api_key_id, tier_id)
        tier = tier_manager.get_tier(tier_id)
        
        # Calculate quota status
        quota_used = usage_snapshot.billing_period
        quota_limit = tier.quota_per_billing_period
        quota_remaining = max(0, quota_limit - quota_used)
        quota_percentage = (quota_used / quota_limit * 100) if quota_limit > 0 else 0
        
        # Calculate billing period (simplified - using monthly)
        now = datetime.utcnow()
        period_start = datetime(now.year, now.month, 1)
        if now.month == 12:
            period_end = datetime(now.year + 1, 1, 1)
        else:
            period_end = datetime(now.year, now.month + 1, 1)
        
        days_remaining = (period_end - now).days
        
        # Estimate exhaustion date
        estimated_exhaustion = None
        days_until_exhaustion = None
        
        if quota_used > 0 and quota_remaining > 0:
            # Calculate daily average usage
            days_elapsed = (now - period_start).days + 1
            daily_avg = quota_used / days_elapsed
            
            if daily_avg > 0:
                days_until_exhaustion = int(quota_remaining / daily_avg)
                estimated_exhaustion = now + timedelta(days=days_until_exhaustion)
        
        response_data = {
            'quota': {
                'limit': quota_limit,
                'used': quota_used,
                'remaining': quota_remaining,
                'percentage': round(quota_percentage, 2)
            },
            'billingPeriod': {
                'start': period_start.isoformat(),
                'end': period_end.isoformat(),
                'daysRemaining': days_remaining
            }
        }
        
        if estimated_exhaustion:
            response_data['estimatedExhaustion'] = {
                'date': estimated_exhaustion.isoformat(),
                'daysUntil': days_until_exhaustion
            }
        
        return jsonify(response_data), 200
        
    finally:
        config_session.close()



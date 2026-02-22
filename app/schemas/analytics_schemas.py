"""Schemas for analytics endpoints."""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class UsageWindow(BaseModel):
    """Usage data for a time window."""
    perSecond: int
    perMinute: int
    perHour: int
    perDay: int
    billingPeriod: int


class LimitWindow(BaseModel):
    """Limit data for a time window."""
    perSecond: Optional[int]
    perMinute: Optional[int]
    perHour: Optional[int]
    perDay: Optional[int]
    billingPeriod: int


class CurrentUsageResponse(BaseModel):
    """Response schema for current usage."""
    usage: UsageWindow
    limits: LimitWindow


class QuotaInfo(BaseModel):
    """Quota information."""
    used: int
    limit: int
    remaining: int
    percentage: float


class BillingPeriodInfo(BaseModel):
    """Billing period information."""
    start: datetime
    end: datetime
    daysRemaining: int


class EstimatedExhaustion(BaseModel):
    """Estimated quota exhaustion."""
    date: datetime
    daysUntil: int


class QuotaStatusResponse(BaseModel):
    """Response schema for quota status."""
    quota: QuotaInfo
    billingPeriod: BillingPeriodInfo
    estimatedExhaustion: Optional[EstimatedExhaustion]


class EndpointStats(BaseModel):
    """Statistics for a single endpoint."""
    endpoint: str
    requests: int
    successRate: float
    avgResponseTime: int


class EndpointBreakdownResponse(BaseModel):
    """Response schema for endpoint breakdown."""
    endpoints: list[EndpointStats]
    period: str

"""Schemas for API key management endpoints."""
from pydantic import BaseModel, Field, validator
from typing import Optional
from datetime import datetime


class CreateKeyRequest(BaseModel):
    """Request schema for creating an API key."""
    userId: str = Field(..., min_length=3, max_length=100, description="User identifier")
    tierId: str = Field(..., description="Tier ID (free, pro, enterprise)")
    
    @validator('tierId')
    def validate_tier(cls, v):
        """Validate tier ID is one of the allowed values."""
        allowed_tiers = ['free', 'pro', 'enterprise']
        if v not in allowed_tiers:
            raise ValueError(f'tierId must be one of: {", ".join(allowed_tiers)}')
        return v
    
    class Config:
        schema_extra = {
            "example": {
                "userId": "demo-user",
                "tierId": "free"
            }
        }


class KeyMetadata(BaseModel):
    """API key metadata response."""
    id: str
    userId: str
    tierId: str
    createdAt: datetime
    isActive: bool
    
    class Config:
        orm_mode = True


class CreateKeyResponse(BaseModel):
    """Response schema for creating an API key."""
    key: str = Field(..., description="Raw API key value (only shown once)")
    metadata: KeyMetadata


class ListKeysResponse(BaseModel):
    """Response schema for listing API keys."""
    keys: list[KeyMetadata]


class RevokeKeyResponse(BaseModel):
    """Response schema for revoking an API key."""
    success: bool
    message: str

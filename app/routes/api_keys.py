"""API Keys routes for key management endpoints (v1)."""
from flask import Blueprint, request, jsonify
from pydantic import ValidationError as PydanticValidationError

from app.services.api_key_manager import APIKeyManager
from app.database import get_config_session
from app.errors import ValidationError, ResourceNotFoundError
from app.logging_config import get_logger
from app.schemas.api_key_schemas import (
    CreateKeyRequest,
    CreateKeyResponse,
    ListKeysResponse,
    RevokeKeyResponse,
    KeyMetadata
)

logger = get_logger(__name__)

api_keys_bp = Blueprint('api_keys', __name__, url_prefix='/api/v1/keys')


@api_keys_bp.route('', methods=['POST'], strict_slashes=False)
def create_key():
    """
    Create a new API key.
    
    Validates request using Pydantic schema.
    Returns structured response with key and metadata.
    
    Requirements: 1.1, 1.2
    """
    # Validate request body with schema
    try:
        request_data = CreateKeyRequest(**request.get_json())
    except PydanticValidationError as e:
        raise ValidationError(str(e))
    except TypeError:
        raise ValidationError('Request body is required')
    
    # Generate API key
    db_session = get_config_session()
    try:
        api_key_manager = APIKeyManager(db_session)
        raw_key, api_key = api_key_manager.generate_key(
            request_data.userId, 
            request_data.tierId
        )
        
        logger.info(
            'API key created',
            extra={
                'extra_fields': {
                    'key_id': str(api_key.id),
                    'user_id': request_data.userId,
                    'tier_id': request_data.tierId
                }
            }
        )
        
        # Build response using schema
        response = CreateKeyResponse(
            key=raw_key,
            metadata=KeyMetadata(
                id=str(api_key.id),
                userId=str(api_key.user_id),
                tierId=api_key.tier_id,
                createdAt=api_key.created_at,
                isActive=api_key.is_active
            )
        )
        
        return jsonify(response.dict()), 201
        
    except ValueError as e:
        raise ValidationError(str(e))
    finally:
        db_session.close()


@api_keys_bp.route('', methods=['GET'], strict_slashes=False)
def list_keys():
    """
    List all active API keys for a user.
    
    Query parameters:
        userId: User identifier (required)
    
    Requirements: 1.3
    """
    user_id = request.args.get('userId')
    
    if not user_id:
        raise ValidationError('userId query parameter is required')
    
    # List keys
    db_session = get_config_session()
    try:
        api_key_manager = APIKeyManager(db_session)
        keys = api_key_manager.list_keys(user_id)
        
        # Build response using schema
        keys_data = [
            KeyMetadata(
                id=str(key.id),
                userId=str(key.user_id),
                tierId=key.tier_id,
                createdAt=key.created_at,
                isActive=key.is_active
            )
            for key in keys
        ]
        
        response = ListKeysResponse(keys=keys_data)
        
        logger.debug(
            'API keys listed',
            extra={
                'extra_fields': {
                    'user_id': user_id,
                    'count': len(keys_data)
                }
            }
        )
        
        return jsonify(response.dict()), 200
        
    finally:
        db_session.close()


@api_keys_bp.route('/<key_id>', methods=['DELETE'], strict_slashes=False)
def revoke_key(key_id):
    """
    Revoke an API key.
    
    Path parameters:
        key_id: UUID of the key to revoke
    
    Requirements: 1.4
    """
    db_session = get_config_session()
    try:
        api_key_manager = APIKeyManager(db_session)
        success = api_key_manager.revoke_key(key_id)
        
        if not success:
            raise ResourceNotFoundError(f'API key {key_id} not found')
        
        logger.info(
            'API key revoked',
            extra={
                'extra_fields': {
                    'key_id': key_id
                }
            }
        )
        
        response = RevokeKeyResponse(
            success=True,
            message='API key revoked successfully'
        )
        
        return jsonify(response.dict()), 200
        
    finally:
        db_session.close()

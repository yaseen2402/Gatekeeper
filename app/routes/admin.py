"""Admin blueprint for tier management endpoints."""
from flask import Blueprint

admin_bp = Blueprint('admin', __name__, url_prefix='/api/admin')


@admin_bp.route('/tiers', methods=['GET'])
def list_tiers():
    """List all available tiers."""
    # TODO: Implement in Task 15.1
    return {'message': 'List tiers endpoint - to be implemented'}


@admin_bp.route('/tiers', methods=['POST'])
def create_tier():
    """Create a new tier."""
    # TODO: Implement in Task 15.2
    return {'message': 'Create tier endpoint - to be implemented'}


@admin_bp.route('/tiers/<tier_id>', methods=['PUT'])
def update_tier(tier_id):
    """Update an existing tier."""
    # TODO: Implement in Task 15.3
    return {'message': f'Update tier {tier_id} endpoint - to be implemented'}

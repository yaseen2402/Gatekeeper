"""Subscriptions blueprint for subscription management endpoints."""
from flask import Blueprint

subscriptions_bp = Blueprint('subscriptions', __name__, url_prefix='/api/subscriptions')


@subscriptions_bp.route('/upgrade', methods=['POST'])
def upgrade_tier():
    """Upgrade user tier."""
    # TODO: Implement in Task 17.1
    return {'message': 'Upgrade tier endpoint - to be implemented'}


@subscriptions_bp.route('/downgrade', methods=['POST'])
def downgrade_tier():
    """Downgrade user tier."""
    # TODO: Implement in Task 17.2
    return {'message': 'Downgrade tier endpoint - to be implemented'}


@subscriptions_bp.route('/current', methods=['GET'])
def get_current_subscription():
    """Get current subscription details."""
    # TODO: Implement in Task 17.3
    return {'message': 'Current subscription endpoint - to be implemented'}

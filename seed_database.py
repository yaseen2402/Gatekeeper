"""Seed database with default tiers."""
from app.main import create_app
from app.database import get_config_session
from app.models.config_models import Tier

def seed_tiers():
    """Create default tier configurations."""
    app = create_app()
    
    with app.app_context():
        session = get_config_session()
        
        try:
            # Create or update default tiers
            tiers = [
                Tier(
                    id='free',
                    name='Free',
                    limit_per_second=2,
                    limit_per_minute=10,
                    limit_per_hour=100,
                    limit_per_day=100000,
                    quota_per_billing_period=1000000,
                    billing_period_days=30,
                    price_cents=0,
                    features=[]
                ),
                Tier(
                    id='pro',
                    name='Pro',
                    limit_per_second=100,
                    limit_per_minute=6000,
                    limit_per_hour=100000,
                    limit_per_day=1000000,
                    quota_per_billing_period=10000000,
                    billing_period_days=30,
                    price_cents=2900,
                    features=[]
                ),
                Tier(
                    id='enterprise',
                    name='Enterprise',
                    limit_per_second=1000,
                    limit_per_minute=60000,
                    limit_per_hour=1000000,
                    limit_per_day=10000000,
                    quota_per_billing_period=100000000,
                    billing_period_days=30,
                    price_cents=9900,
                    features=[]
                )
            ]
            
            for tier in tiers:
                session.merge(tier)
            
            session.commit()
            print("✓ Created default tiers: free, pro, enterprise")
            
        except Exception as e:
            session.rollback()
            print(f"✗ Error creating tiers: {e}")
        finally:
            session.close()

if __name__ == '__main__':
    seed_tiers()

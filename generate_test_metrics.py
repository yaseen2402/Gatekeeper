"""Generate test metrics data for development."""
from datetime import datetime, timedelta
import uuid
from app.main import create_app
from app.database import get_metrics_session, get_config_session
from app.models.metrics_models import EndpointMetrics, UsageMetricsMinute
from app.models.config_models import APIKey

def generate_test_metrics():
    """Generate test endpoint metrics."""
    app = create_app()
    
    with app.app_context():
        config_session = get_config_session()
        metrics_session = get_metrics_session()
        
        try:
            # Get first API key
            api_key = config_session.query(APIKey).first()
            if not api_key:
                print("No API keys found. Please create an API key first.")
                return
            
            print(f"Using API key: {api_key.id}")
            
            # Generate metrics for the last 7 days
            now = datetime.utcnow()
            endpoints = ['/api/users', '/api/products', '/api/orders', '/api/analytics']
            
            for days_ago in range(7):
                date = now - timedelta(days=days_ago)
                
                for endpoint in endpoints:
                    # Create endpoint metrics
                    metric = EndpointMetrics(
                        time_bucket=date.replace(hour=12, minute=0, second=0, microsecond=0),
                        api_key_id=api_key.id,
                        endpoint=endpoint,
                        request_count=100 + (days_ago * 10),
                        success_count=95 + (days_ago * 9),
                        avg_response_time_ms=50.0 + (days_ago * 5)
                    )
                    metrics_session.add(metric)
            
            metrics_session.commit()
            print(f"✓ Generated test metrics for {len(endpoints)} endpoints over 7 days")
            
        except Exception as e:
            metrics_session.rollback()
            print(f"✗ Error generating metrics: {e}")
            import traceback
            traceback.print_exc()
        finally:
            config_session.close()
            metrics_session.close()

if __name__ == '__main__':
    generate_test_metrics()

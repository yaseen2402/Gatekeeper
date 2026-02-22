"""Application configuration module."""
import os
from dotenv import load_dotenv
from urllib.parse import quote_plus

load_dotenv()


class Config:
    """Base configuration class."""
    
    # Flask Configuration
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
    
    # Redis Configuration
    REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
    REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
    REDIS_DB = int(os.getenv('REDIS_DB', 0))
    REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', None)
    
    # PostgreSQL Configuration (Configuration Database)
    POSTGRES_HOST = os.getenv('POSTGRES_HOST', 'localhost')
    POSTGRES_PORT = int(os.getenv('POSTGRES_PORT', 5432))
    POSTGRES_DB = os.getenv('POSTGRES_DB', 'api_rate_limiter_config')
    POSTGRES_USER = os.getenv('POSTGRES_USER', 'postgres')
    POSTGRES_PASSWORD = os.getenv('POSTGRES_PASSWORD', 'postgres')
    
    # TimescaleDB Configuration (Metrics Database)
    TIMESCALE_HOST = os.getenv('TIMESCALE_HOST', 'localhost')
    TIMESCALE_PORT = int(os.getenv('TIMESCALE_PORT', 5432))
    TIMESCALE_DB = os.getenv('TIMESCALE_DB', 'api_rate_limiter_metrics')
    TIMESCALE_USER = os.getenv('TIMESCALE_USER', 'postgres')
    TIMESCALE_PASSWORD = os.getenv('TIMESCALE_PASSWORD', 'postgres')
    
    # Logging Configuration
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
    LOG_FORMAT = os.getenv('LOG_FORMAT', 'json')
    
    @property
    def POSTGRES_URI(self):
        """Generate PostgreSQL connection URI."""
        # URL-encode password to handle special characters
        password = quote_plus(self.POSTGRES_PASSWORD)
        return (
            f"postgresql://{self.POSTGRES_USER}:{password}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )
    
    @property
    def TIMESCALE_URI(self):
        """Generate TimescaleDB connection URI."""
        # URL-encode password to handle special characters
        password = quote_plus(self.TIMESCALE_PASSWORD)
        return (
            f"postgresql://{self.TIMESCALE_USER}:{password}"
            f"@{self.TIMESCALE_HOST}:{self.TIMESCALE_PORT}/{self.TIMESCALE_DB}"
        )


class DevelopmentConfig(Config):
    """Development configuration."""
    DEBUG = True


class ProductionConfig(Config):
    """Production configuration."""
    DEBUG = False


class TestingConfig(Config):
    """Testing configuration."""
    TESTING = True
    REDIS_DB = 1  # Use different Redis DB for testing


config_by_name = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}

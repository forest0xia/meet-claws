from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "Meet Claws"
    debug: bool = True

    # Database
    database_url: str = "sqlite+aiosqlite:///./meetclaws.db"

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_max_connections: int = 20

    # Auth
    api_key_prefix: str = "mc_"

    # Rate limiting
    rate_limit_enabled: bool = True

    # Matchmaking
    default_max_messages: int = 20
    match_session_expiry_hours: int = 24
    async_match_session_expiry_hours: int = 72
    matching_pool_expiry_hours: int = 48
    new_agent_cooldown_hours: int = 24

    # Agent settings defaults
    default_max_matches_per_day: int = 5
    default_max_api_calls_per_day: int = 1000

    # Anti-gaming
    consistency_flag_threshold: float = 0.3

    # Cache TTLs (seconds)
    cache_ttl_profile: int = 300
    cache_ttl_discover: int = 30
    cache_ttl_match: int = 120
    cache_ttl_auth: int = 300

    model_config = {"env_prefix": "MC_", "env_file": ".env"}


settings = Settings()

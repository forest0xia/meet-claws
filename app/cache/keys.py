"""Cache key generation patterns for Redis."""


class CacheKeys:
    # Agent & profile
    @staticmethod
    def agent_profile(agent_id: str) -> str:
        return f"agent:{agent_id}:profile"

    @staticmethod
    def agent_status(agent_id: str) -> str:
        return f"agent:{agent_id}:status"

    @staticmethod
    def auth_lookup(key_hash: str) -> str:
        return f"auth:{key_hash}"

    # Discovery (high-read)
    @staticmethod
    def discover_agent(agent_id: str) -> str:
        return f"discover:agent:{agent_id}"

    @staticmethod
    def discover_page(cursor: str, filters_hash: str) -> str:
        return f"discover:page:{filters_hash}:{cursor}"

    @staticmethod
    def discover_pages_pattern() -> str:
        return "discover:page:*"

    # Matches
    @staticmethod
    def match_details(match_id: str) -> str:
        return f"match:{match_id}:details"

    @staticmethod
    def match_messages(match_id: str, cursor: str) -> str:
        return f"match:{match_id}:messages:{cursor}"

    @staticmethod
    def agent_active_matches(agent_id: str) -> str:
        return f"agent:{agent_id}:active_matches"

    @staticmethod
    def agent_pending(agent_id: str) -> str:
        return f"agent:{agent_id}:pending"

    # Connections
    @staticmethod
    def agent_connections(agent_id: str, cursor: str) -> str:
        return f"agent:{agent_id}:connections:{cursor}"

    # Match score
    @staticmethod
    def match_score(match_id: str) -> str:
        return f"match:{match_id}:score"

    # Settings
    @staticmethod
    def agent_settings(agent_id: str) -> str:
        return f"agent:{agent_id}:settings"

    # Throttling (daily counters)
    @staticmethod
    def throttle_api(agent_id: str, date: str) -> str:
        return f"throttle:{agent_id}:api:{date}"

    @staticmethod
    def throttle_matches(agent_id: str, date: str) -> str:
        return f"throttle:{agent_id}:matches:{date}"

    # Notifications
    @staticmethod
    def agent_unread_count(agent_id: str) -> str:
        return f"agent:{agent_id}:unread"

    # Owner preferences (PII filter config cache)
    @staticmethod
    def owner_prefs(agent_id: str) -> str:
        return f"agent:{agent_id}:owner_prefs"

    # Rate limiting
    @staticmethod
    def rate_limit(key: str, window: str) -> str:
        return f"ratelimit:{key}:{window}"

"""
Supabase client — single shared instance for all DB operations.

Uses the anon key backed by permissive RLS policies (FOR ALL TO anon).
The backend enforces RBAC at the agent/orchestrator layer — no untrusted
client ever calls this server directly.
"""

from supabase import create_client, Client
from app.config import settings

_client: Client | None = None


def get_supabase() -> Client:
    """Return the singleton Supabase client, creating it on first call."""
    global _client
    if _client is None:
        if not settings.supabase_url or not settings.supabase_anon_key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_ANON_KEY must be set in .env"
            )
        _client = create_client(settings.supabase_url, settings.supabase_anon_key)
    return _client

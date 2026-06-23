from functools import lru_cache

from supabase import Client, create_client

from app.core.config import get_settings


@lru_cache(maxsize=1)
def get_supabase_anon_client() -> Client:
    settings = get_settings()
    if not settings.supabase_url:
        raise ValueError("SUPABASE_URL is required")
    if not settings.supabase_anon_key:
        raise ValueError("SUPABASE_ANON_KEY is required")
    return create_client(settings.supabase_url, settings.supabase_anon_key)

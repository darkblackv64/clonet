"""Auth package: Supabase JWT verification + FastAPI user dependencies."""

from auth.supabase import CurrentUser
from auth.supabase import get_current_user
from auth.supabase import get_optional_user


__all__ = [
    'CurrentUser',
    'get_current_user',
    'get_optional_user',
]

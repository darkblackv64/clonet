"""Flatten an app's routes into (full_path, route) pairs for route-shape tests.

FastAPI 0.16x stopped copying an included router's routes into `app.routes`;
it now keeps one `_IncludedRouter` wrapper per `include_router` call. Tests
that scanned `app.routes` then found nothing to check: the rate-limit guard
failed, and the CORS method check passed while looking at no API routes at
all. Older FastAPI (plain routes, already prefixed) is handled too.
"""

from collections.abc import Iterator
from collections.abc import Sequence

from starlette.routing import BaseRoute


def iter_routes(routes: Sequence[BaseRoute], prefix: str = '') -> Iterator[tuple[str, BaseRoute]]:
    """Yield every leaf route with its full path, descending into included routers."""
    for route in routes:
        included = getattr(route, 'original_router', None)
        if included is not None:
            child_prefix = prefix + getattr(route.include_context, 'prefix', '')
            yield from iter_routes(included.routes, child_prefix)
        else:
            yield prefix + getattr(route, 'path', ''), route

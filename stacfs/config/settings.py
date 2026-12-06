"""Numeric settings of the config file (§9.4, §13)."""

import math
from collections.abc import Callable, Mapping
from types import MappingProxyType

from stacfs.config.cache import Cache
from stacfs.config.columns import columns
from stacfs.config.lifetimes import Lifetimes
from stacfs.config.limits import Limits
from stacfs.config.net import Net
from stacfs.config.search import Search
from stacfs.config.zips import Zips
from stacfs.invalid import Invalid

NET = MappingProxyType(
    {
        "timeout_seconds": "timeout",
        "max_retries": "retries",
        "max_retry_after_seconds": "retry_after",
        "max_redirects": "redirects",
        "max_json_bytes": "json_bytes",
        "max_connections_per_host": "connections",
    }
)
LIFETIMES = MappingProxyType(
    {
        "item_ttl_seconds": "item",
        "meta_ttl_seconds": "meta",
        "result_ttl_seconds": "result",
        "token_refresh_margin_seconds": "margin",
        "failure_ttl_seconds": "failure",
    }
)
SEARCH = MappingProxyType(
    {
        "max_result_items": "items",
        "default_limit": "limit",
        "max_page_walk": "walk",
        "max_listed_pages": "pages",
        "max_query_dirs": "dirs",
        "static_scan_limit": "scan",
        "tsv_columns": "columns",
    }
)
CACHE = MappingProxyType(
    {
        "block_cache_bytes": "blocks",
        "max_spool_bytes": "largest",
        "spool_bytes": "spool",
    }
)
ZIPS = MappingProxyType(
    {
        "max_zip_products": "count",
        "zip_cache_bytes": "cache",
        "zip_idle_seconds": "idle",
        "zip_jump_bytes": "jump",
    }
)
KEYS = frozenset().union(NET, LIFETIMES, SEARCH, CACHE, ZIPS)
_FLOOR = MappingProxyType({"max_retries": 0, "max_redirects": 0})
_CEILING = MappingProxyType({"max_listed_pages": 9999})


def settings(doc: Mapping[str, object]) -> tuple[Net, Limits] | Invalid:
    """Return the transport settings and limits that ``doc`` sets.

    Each value must be a number of the field's type, at least 1 (at least
    0 for ``max_retries`` and ``max_redirects``); ``max_listed_pages`` is at
    most 9999. ``tsv_columns`` is a list of property names. Keys not in
    ``KEYS`` are ignored here.

    Args:
        doc: The top-level config mapping.

    Returns:
        The settings, or why a value is refused.
    """
    net = _group(Net, doc, NET)
    lifetimes = _group(Lifetimes, doc, LIFETIMES)
    search = _group(Search, doc, SEARCH)
    cache = _group(Cache, doc, CACHE)
    zips = _group(Zips, doc, ZIPS)
    if isinstance(net, Invalid):
        return net
    if isinstance(lifetimes, Invalid):
        return lifetimes
    if isinstance(search, Invalid):
        return search
    if isinstance(cache, Invalid):
        return cache
    if isinstance(zips, Invalid):
        return zips
    return net, Limits(lifetimes, search, cache, zips)


def _group[T](
    kind: Callable[..., T], doc: Mapping[str, object], keys: Mapping[str, str]
) -> T | Invalid:
    base = kind()
    changes: dict[str, int | float | tuple[str, ...]] = {}
    for key, attr in keys.items():
        if key in doc:
            span = (_FLOOR.get(key, 1), _CEILING.get(key, math.inf))
            whole = isinstance(getattr(base, attr), int)
            value = (
                columns(doc[key])
                if key == "tsv_columns"
                else _number(key, doc[key], span, whole=whole)
            )
            if isinstance(value, Invalid):
                return value
            changes[attr] = value
    return kind(**changes)


def _number(
    key: str, value: object, span: tuple[float, float], *, whole: bool
) -> int | float | Invalid:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return Invalid(f"config: {key} must be a number, not {type(value).__name__}")
    if whole and not isinstance(value, int):
        return Invalid(f"config: {key} must be a whole number")
    if not span[0] <= value <= span[1]:
        return Invalid(f"config: {key} must be from {span[0]} to {span[1]}")
    return value if whole else float(value)

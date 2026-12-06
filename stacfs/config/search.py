"""Bounds of searches, page walks, and listings (§5, §6, §8)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Search:
    """Count limits.

    :ivar items: Most items in the result files (``max_result_items``).
    :ivar limit: Items in the result files of a query without ``limit`` (``default_limit``).
    :ivar walk: Most requests of one page lookup (``max_page_walk``).
    :ivar pages: Most page directories listed (``max_listed_pages``).
    :ivar dirs: Most registered query directories (``max_query_dirs``).
    :ivar scan: Most items a static catalog scan reads (``static_scan_limit``).
    :ivar columns: Item properties in ``results.tsv`` after the fixed
        columns (``tsv_columns``).
    """

    items: int = 1000
    limit: int = 100
    walk: int = 100
    pages: int = 9999
    dirs: int = 1000
    scan: int = 10000
    columns: tuple[str, ...] = ("eo:cloud_cover", "platform", "gsd", "proj:code")

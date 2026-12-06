"""The section "This mount" at the end of ``/llms.txt``: providers, limits, and rules."""

from collections.abc import Mapping
from fnmatch import fnmatchcase

from stacfs.cli.target import target
from stacfs.config.model import Config
from stacfs.nodes.source import Source


def live(config: Config, sources: Mapping[str, Source], *, zips: bool) -> str:
    """Return the section that describes this mount, built from its settings.

    It sends no request: provider status is in ``/.stac/providers.json``.
    Credentials never appear, and targets are redacted as hrefs are.

    Args:
        config: The parsed configuration.
        sources: Directory name to provider.
        zips: Whether on-demand zips are shown (``--cdse-zip``).

    Returns:
        The Markdown text, starting with an empty line.
    """
    search = config.limits.search
    ttl = config.limits.lifetimes.result
    columns = ", ".join(f"`{c}`" for c in search.columns) or "none"
    lines = [
        "",
        "## This mount",
        "",
        "This section describes this mount: its providers and the settings in effect.",
        (
            "`/.stac/providers.json` tells whether each provider can be reached,"
            " and `/.stac/config.json` shows every setting."
        ),
        "",
        "Providers:",
        "",
        *(
            f"- `{name}`: {'a STAC API' if s.spec.api else 'detected on first access'},"
            f" at {target(s.spec)}"
            for name, s in sorted(sources.items())
        ),
        "",
        "Limits:",
        "",
        (
            f"- `default_limit`: {search.limit} items in the result files"
            " of a query without `limit`."
        ),
        f"- `max_result_items`: at most {search.items} items in the result files.",
        f"- `result_ttl_seconds`: a result set lives {ttl:g} s without access.",
        f"- `max_page_walk`: at most {search.walk} requests for one page lookup.",
        f"- `max_listed_pages`: at most {search.pages} page directories are listed.",
        f"- `max_query_dirs`: at most {search.dirs} query directories at once.",
        f"- `tsv_columns`: {columns}",
        f"- `cdse_zip`: {'on' if zips else 'off'}",
        "",
        "Asset file names and band types, by provider; the first matching rule wins.",
    ]
    for name, source in sorted(sources.items()):
        renames = [
            f"- `{r.key.pattern}` → `{r.name}`{_where(r.collection)}"
            for r in (*source.rules, *source.spec.rules)
            if fnmatchcase(name, r.provider)
        ]
        types = [
            f"- `{f.key.pattern}`{_where(f.collection)}: "
            + ", ".join(t if n is None else f"{t} (nodata {n})" for t, n in f.bands)
            for f in source.spec.bands
            if fnmatchcase(name, f.provider)
        ]
        lines += [
            "",
            f"### `{name}`",
            "",
            *_listed("Rename rules", renames),
            *_listed("Band types", types),
        ]
    return "\n".join(lines).rstrip("\n") + "\n"


def _where(collection: str) -> str:
    return "" if collection == "*" else f" in collections `{collection}`"


def _listed(title: str, rows: list[str]) -> list[str]:
    return [f"{title}:", "", *rows, ""] if rows else [f"{title}: none.", ""]

#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["click>=8.4", "httpx2>=2.5", "loguru>=0.7"]
# ///
"""List the collections of a STAC API as TSV; by default Microsoft Planetary Computer."""

import csv
import json
import sys
from typing import cast
from urllib.parse import urljoin, urlsplit

import click
import httpx2
from loguru import logger

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
MAX_PAGES = 100
MAX_BYTES = 64 * 1024 * 1024
COLUMNS = ("id", "title", "start", "end", "account", "container", "advertised_account")


def _page(client: httpx2.Client, url: str) -> tuple[list[Json], str | None]:
    """Fetch one page of the collection list.

    Args:
        client: HTTP client for the request.
        url: Page URL.

    Returns:
        The ``collections`` array of the page, empty if missing, and the
        absolute URL of its first ``next`` link on the origin of ``url``, or
        None without one.

    Raises:
        click.ClickException: On a status other than 200, a body above
            ``MAX_BYTES``, or a body that is not a JSON object.
    """
    where = urlsplit(url)._replace(query="", fragment="").geturl()
    with client.stream("GET", url) as resp:
        if resp.status_code != httpx2.codes.OK.value:
            raise click.ClickException(f"GET {where} failed: HTTP {resp.status_code}")
        body = bytearray()
        for chunk in resp.iter_bytes():
            body += chunk
            if len(body) > MAX_BYTES:
                raise click.ClickException(
                    f"GET {where} returned more than {MAX_BYTES} bytes"
                )
    try:
        doc = cast("Json", json.loads(body))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise click.ClickException(f"GET {where} did not return JSON") from None
    if not isinstance(doc, dict):
        raise click.ClickException(f"GET {where} returned JSON that is not an object")
    entries = doc.get("collections")
    links = doc.get("links")
    for link in links if isinstance(links, list) else []:
        match link:
            # pyrefly: ignore[not-callable]
            case {"rel": "next", "href": href} if isinstance(href, str):
                nxt = urljoin(url, href)
                if urlsplit(nxt)[:2] == urlsplit(url)[:2]:
                    return entries if isinstance(entries, list) else [], nxt
                logger.warning(
                    "not following a next link to another origin: {}",
                    urlsplit(nxt).netloc,
                )
    return entries if isinstance(entries, list) else [], None


def _row(collection: dict[str, Json]) -> dict[str, str]:
    """Summarize a collection as the values of ``COLUMNS``.

    Server text is untrusted: whitespace runs become one space, and other
    non-printable characters, such as terminal escapes and bidirectional
    overrides, are removed. A missing or non-text value becomes "", and a
    null end of the first temporal interval becomes "open".

    Args:
        collection: Collection object.

    Returns:
        Cleaned text for each column name.
    """
    node: Json = collection
    for key in ("extent", "temporal", "interval"):
        node = node.get(key) if isinstance(node, dict) else None
    match node:
        case [[start, None, *_], *_]:
            span: tuple[object, object] = (start, "open")
        case [[start, end, *_], *_]:
            span = (start, end)
        case _:
            span = (None, None)
    raw = {
        "id": collection.get("id"),
        "title": collection.get("title"),
        "start": span[0],
        "end": span[1],
        "account": collection.get("msft:storage_account"),
        "container": collection.get("msft:container"),
        "advertised_account": str(
            collection.get("msft:requires_account") is True
        ).lower(),
    }
    text = {key: value for key, value in raw.items() if isinstance(value, str)}
    return {
        key: " ".join(
            "".join(
                filter(str.isprintable, " ".join(text.get(key, "").split()))
            ).split()
        )
        for key in COLUMNS
    }


@click.command()
@click.option("-u", "--url", default=PC_STAC, show_default=True, help="STAC API root.")
@click.option(
    "-t", "--timeout", default=30.0, show_default=True, help="Seconds per request."
)
@click.option(
    "-l",
    "--logfile",
    type=click.Path(dir_okay=False),
    help="Also write diagnostics to this file.",
)
@click.option("-L", "--loglevel", default="INFO", show_default=True)
def main(*, url: str, timeout: float, logfile: str | None, loglevel: str) -> None:
    """Print a header and one TSV line per collection to stdout.

    Diagnostics go to stderr. A repeated page URL ends the walk through the
    ``next`` links.

    Args:
        url: STAC API root.
        timeout: Seconds per request.
        logfile: Also write diagnostics to this file.
        loglevel: Diagnostic level.

    Raises:
        click.BadParameter: If the API root is not an http or https URL.
        click.ClickException: If the collection list has more than
            ``MAX_PAGES`` pages.
    """
    logger.remove()
    _ = logger.add(sys.stderr, level=loglevel.upper())
    if logfile:
        _ = logger.add(logfile, level=loglevel.upper())
    if urlsplit(url).scheme not in {"http", "https"}:
        raise click.BadParameter("must be an http or https URL", param_hint="--url")

    headers = {"User-Agent": "stacfs-pc-collections/0.1", "Accept": "application/json"}
    page: str | None = f"{url.rstrip('/')}/collections"
    seen: list[str] = []
    entries: list[Json] = []
    with httpx2.Client(
        timeout=timeout, headers=headers, follow_redirects=True
    ) as client:
        while page and page not in seen:
            if len(seen) == MAX_PAGES:
                raise click.ClickException(
                    f"the collection list has more than {MAX_PAGES} pages"
                )
            seen.append(page)
            found, page = _page(client, page)
            entries += found

    rows = [
        _row(e) for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)
    ]
    logger.info(
        "{} collections; {} entries without a string id skipped",
        len(rows),
        len(entries) - len(rows),
    )
    out = csv.DictWriter(
        sys.stdout, fieldnames=COLUMNS, delimiter="\t", lineterminator="\n"
    )
    out.writeheader()
    out.writerows(rows)


if __name__ == "__main__":
    main()  # pylint: disable=no-value-for-parameter,missing-kwoa

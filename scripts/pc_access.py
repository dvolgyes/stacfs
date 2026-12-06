#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["click>=8.4", "httpx2>=2.5", "loguru>=0.7"]
# ///
"""Test which Planetary Computer collections really need an account.

Reads the TSV of ``pc_collections.py`` on stdin and writes it to stdout
with a ``requires_account`` column. A collection that advertises an account
requirement gets an anonymous SAS token and a 1-byte read of one asset:
"true" if the token or the read is refused, "false" if the read works, and
"unknown" if the test cannot run. Other collections get "false".
"""

import csv
import re
import sys
from typing import cast
from urllib.parse import quote, urlsplit

import click
import httpx2
from loguru import logger

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
PC_SAS = "https://planetarycomputer.microsoft.com/api/sas/v1"
ACCOUNT = re.compile(r"[a-z0-9]{3,24}")
DENIED = frozenset({401, 403, 409})


def _asset(client: httpx2.Client, root: str, cid: str, account: str) -> str | None:
    """Find an asset of the first item of a collection in its storage account.

    Args:
        client: HTTP client for the request.
        root: STAC API root URL.
        cid: Collection id.
        account: Azure storage account of the collection.

    Returns:
        The https URL of the first asset on ``{account}.blob.core.windows.net``,
        or None if there is no item or no such asset.
    """
    resp = client.get(
        f"{root}/collections/{quote(cid, safe='')}/items", params={"limit": 1}
    )
    doc = (
        cast("Json", resp.json()) if resp.status_code == httpx2.codes.OK.value else None
    )
    features = doc.get("features") if isinstance(doc, dict) else None
    first = features[0] if isinstance(features, list) and features else None
    assets = first.get("assets") if isinstance(first, dict) else None
    hrefs = (
        [asset.get("href") for asset in assets.values() if isinstance(asset, dict)]
        if isinstance(assets, dict)
        else []
    )
    host = f"{account}.blob.core.windows.net"
    return next(
        (h for h in hrefs if isinstance(h, str) and urlsplit(h)[:2] == ("https", host)),
        None,
    )


def _probe(client: httpx2.Client, row: dict[str, str], root: str, sas: str) -> str:
    """Test anonymous read access to one collection.

    The token is sent only to the storage account that the collection names,
    and it is never logged.

    Args:
        client: HTTP client that does not follow redirects.
        row: TSV row with ``id`` and ``account``.
        root: STAC API root URL.
        sas: Planetary Computer SAS API root URL.

    Returns:
        "true" if access is refused, "false" if the read works, "unknown" if
        the test cannot run.
    """
    if not ACCOUNT.fullmatch(row["account"]):
        return "unknown"
    href = _asset(client, root, row["id"], row["account"])
    if href is None:
        return "unknown"
    resp = client.get(f"{sas}/token/{quote(row['id'], safe='')}")
    if resp.status_code in DENIED:
        return "true"
    doc = (
        cast("Json", resp.json()) if resp.status_code == httpx2.codes.OK.value else None
    )
    token = doc.get("token") if isinstance(doc, dict) else None
    if not isinstance(token, str):
        return "unknown"
    sep = "&" if urlsplit(href).query else "?"
    status = client.get(
        f"{href}{sep}{token}", headers={"Range": "bytes=0-0"}
    ).status_code
    return (
        "true"
        if status in DENIED
        else {200: "false", 206: "false"}.get(status, "unknown")
    )


@click.command()
@click.option("-u", "--url", default=PC_STAC, show_default=True, help="STAC API root.")
@click.option(
    "-s", "--sas-url", "sas", default=PC_SAS, show_default=True, help="SAS API root."
)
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
def main(
    *, url: str, sas: str, timeout: float, logfile: str | None, loglevel: str
) -> None:
    """Add a tested ``requires_account`` column to the collection TSV on stdin.

    Args:
        url: STAC API root.
        sas: SAS API root.
        timeout: Seconds per request.
        logfile: Also write diagnostics to this file.
        loglevel: Diagnostic level.

    Raises:
        click.ClickException: If stdin lacks the ``id``, ``account`` or
            ``advertised_account`` column.
    """
    logger.remove()
    _ = logger.add(sys.stderr, level=loglevel.upper())
    if logfile:
        _ = logger.add(logfile, level=loglevel.upper())
    reader = csv.DictReader(sys.stdin, delimiter="\t")
    fields = list(reader.fieldnames or [])
    if not {"id", "account", "advertised_account"} <= set(fields):
        raise click.ClickException("stdin must be the TSV of pc_collections.py")

    headers = {"User-Agent": "stacfs-pc-access/0.1"}
    rows: list[dict[str, str]] = []
    with httpx2.Client(
        timeout=timeout, headers=headers, follow_redirects=False
    ) as client:
        for row in reader:
            advertised = row["advertised_account"] == "true"
            try:
                tested = (
                    _probe(client, row, url.rstrip("/"), sas.rstrip("/"))
                    if advertised
                    else "false"
                )
            except (httpx2.HTTPError, ValueError) as exc:
                logger.warning(
                    "{}: access test failed: {}", row["id"], type(exc).__name__
                )
                tested = "unknown"
            if advertised:
                logger.info(
                    "{}: advertises an account; tested requires_account={}",
                    row["id"],
                    tested,
                )
            rows.append(row | {"requires_account": tested})

    out = csv.DictWriter(
        sys.stdout,
        fieldnames=[*fields, "requires_account"],
        delimiter="\t",
        lineterminator="\n",
    )
    out.writeheader()
    out.writerows(rows)


if __name__ == "__main__":
    main()  # pylint: disable=no-value-for-parameter,missing-kwoa

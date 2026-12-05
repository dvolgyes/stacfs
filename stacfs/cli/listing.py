"""The content of ``/.stac/providers.json`` (§3)."""

import json
import os
from collections.abc import Mapping
from pathlib import Path

from stacfs.errors import StacError
from stacfs.net.redact import redact
from stacfs.nodes.source import Source


def listing(sources: Mapping[str, Source]) -> bytes:
    """Return each provider with its target, kind, and connection status.

    The status reads the root document, through the object cache, so a
    provider that cannot be reached shows its error here.

    Args:
        sources: Directory name to provider.

    Returns:
        The JSON document.
    """
    found = [
        {
            "name": name,
            "target": str(source.spec.target)
            if isinstance(source.spec.target, Path)
            else redact(source.spec.target),
            "kind": "api" if source.spec.api else "detected on first access",
            "status": _status(source),
        }
        for name, source in sorted(sources.items())
    ]
    return json.dumps(found, indent=2).encode() + b"\n"


def _status(source: Source) -> str:
    try:
        source.backend.root()
    except StacError as error:
        return error.message or os.strerror(error.code)
    return "ok"

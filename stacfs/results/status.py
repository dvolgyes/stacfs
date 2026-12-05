"""``status.json`` of a query directory (§5.2)."""

import json
from datetime import UTC, datetime

from stacfs.backends.page import PAGE_SIZE
from stacfs.results.outcome import Outcome
from stacfs.stamp import stamp


def status(outcome: Outcome) -> bytes:
    """Return the state, execution time, filter, warnings, and error; sends nothing.

    Args:
        outcome: The snapshots.

    Returns:
        The file content.
    """
    times = [p.executed for _, p in outcome.parts if p.executed is not None]
    warnings = [f"{name}: {w}" for name, p in outcome.parts for w in p.warnings]
    doc = {
        "state": outcome.state,
        "executed_at": stamp(datetime.fromtimestamp(min(times), UTC))
        if times
        else None,
        "name": outcome.name,
        "effective": outcome.query.search_body(),
        "warnings": warnings,
        "error": _error(outcome),
        "request": {
            "providers": {name: p.state for name, p in outcome.parts},
            "page_size": PAGE_SIZE,
            "pages": sum(len(p.pages) for _, p in outcome.parts),
        },
    }
    return (json.dumps(doc, indent=2) + "\n").encode()


def _error(outcome: Outcome) -> dict[str, object] | None:
    if outcome.problem is not None:
        return {"provider": None, "message": outcome.problem, "status": None}
    for name, progress in outcome.parts:
        if progress.failure is not None:
            failure = progress.failure
            return {
                "provider": name,
                "message": failure.message,
                "status": failure.status,
            }
    return None

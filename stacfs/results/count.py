"""``count.txt`` of a query directory (§5.2, §5.3)."""

from stacfs.results.outcome import Outcome


def count(outcome: Outcome) -> bytes:
    """Return the matched count, or ``unknown``, with a newline.

    Args:
        outcome: The snapshots; an ``error`` state raises its failure.

    Returns:
        The file content.
    """
    outcome.hits()
    matched, _ = outcome.matched()
    return f"{'unknown' if matched is None else matched}\n".encode()

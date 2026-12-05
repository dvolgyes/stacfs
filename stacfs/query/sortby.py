"""Validation of the ``sortby`` key (§6.3)."""

from stacfs.invalid import Invalid


def sortby(value: object) -> tuple[tuple[str, str], ...] | Invalid:
    """Validate a non-empty list of ``{"field", "direction"}`` objects.

    The direction is ``asc`` or ``desc``, and ``asc`` when absent.
    """
    if not isinstance(value, list) or not value:
        return Invalid("must be a non-empty list")
    order: list[tuple[str, str]] = []
    for item in value:
        pair = _pair(item)
        if pair is None:
            return Invalid("entries need a field and the direction asc or desc")
        order.append(pair)
    return tuple(order)


def _pair(item: object) -> tuple[str, str] | None:
    if not isinstance(item, dict):
        return None
    field, direction = item.get("field"), item.get("direction", "asc")
    if isinstance(field, str) and field and direction in ("asc", "desc"):
        return field, str(direction)
    return None

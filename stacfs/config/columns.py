"""The ``tsv_columns`` setting: item properties in ``results.tsv`` (§5.2)."""

from stacfs.invalid import Invalid

MOST = 32
LONGEST = 256
_REFUSED = Invalid(
    f"config: tsv_columns must be a list of at most {MOST} distinct "
    f"printable property names of 1 to {LONGEST} characters"
)


def columns(value: object) -> tuple[str, ...] | Invalid:
    """Return the property names of the ``tsv_columns`` list.

    Each name is non-empty, printable (no tab or line break, so a header
    cell stays one cell), at most ``LONGEST`` characters, and appears
    once; the list has at most ``MOST`` names.

    Args:
        value: The configured value.

    Returns:
        The names in order, or why the value is refused.
    """
    if not isinstance(value, list):
        return _REFUSED
    names = tuple(v for v in value if isinstance(v, str))
    if (
        len(names) != len(value)
        or len(names) > MOST
        or len(set(names)) != len(names)
        or not all(n.isprintable() and 0 < len(n) <= LONGEST for n in names)
    ):
        return _REFUSED
    return names

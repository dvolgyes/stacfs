"""The page directory name of a page number (§5.6)."""

from stacfs.paths.reserved import MAX_PAGE


def page_name(number: int) -> str:
    """Return the name of a page.

    Args:
        number: The page number.

    Returns:
        Exactly 4 digits.

    Raises:
        ValueError: ``number`` is outside 1 to 9999.
    """
    if not 1 <= number <= MAX_PAGE:
        raise ValueError(f"page {number} outside 1..{MAX_PAGE}")
    return f"{number:04d}"

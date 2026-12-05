"""Typed scalar values of path-form property filters (§6.2)."""

from stacfs.strict import loads

type Scalar = str | int | float | bool | None
type Value = Scalar | tuple[Scalar, ...]


def scalar(text: str) -> Scalar:
    """Return the JSON scalar that ``text`` spells, else ``text`` itself.

    Integral floats below 2**53 become ``int``, so ``20`` and ``20.0`` give one key.
    """
    try:
        value = loads(text)
    except ValueError:
        return text
    if isinstance(value, float) and value.is_integer() and abs(value) < 2**53:
        return int(value)
    if value is None or isinstance(value, str | int | float):
        return value
    return text

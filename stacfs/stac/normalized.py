"""The result of normalizing a STAC document (D26)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Normalized:
    """A STAC document whose hrefs are absolute remote URLs.

    :ivar doc: The document.
    :ivar removed: Where an href was removed, such as ``links[2] (child)``
        or ``features[0].assets/B04``, for the error log.
    """

    doc: dict[str, object]
    removed: tuple[str, ...]

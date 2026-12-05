"""The note of the ``access`` file on TIFFs without the COG profile (§8.2)."""

from collections.abc import Mapping

NOTE = (
    "note: this TIFF is not marked cloud-optimized; ranged reads work but can be slow\n"
)
_TIFF = frozenset({"tif", "tiff"})


def note(strategy: str, doc: Mapping[str, object], data: str) -> str:
    """Return the note for a ranged TIFF whose ``type`` lacks the COG profile.

    Args:
        strategy: The read strategy, ``range`` or ``spool``.
        doc: The asset object.
        data: The data file name, whose extension tells a TIFF.

    Returns:
        ``NOTE``, or an empty text when no note applies.
    """
    mime = doc.get("type")
    marked = isinstance(mime, str) and "profile=cloud-optimized" in (
        mime.lower().replace(" ", "")
    )
    tiff = data.rpartition(".")[2] in _TIFF
    return NOTE if strategy == "range" and tiff and not marked else ""

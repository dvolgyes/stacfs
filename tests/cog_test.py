"""The note of the ``access`` file on TIFFs without the COG profile (§8.2)."""

import pytest

from stacfs.assets.cog import NOTE, note

COG = "image/tiff; application=geotiff; profile=cloud-optimized"


@pytest.mark.parametrize(
    ("strategy", "mime", "data", "noted"),
    [
        ("range", "image/tiff", "data.tif", True),
        ("range", "image/tiff; application=geotiff", "data.tif", True),
        ("range", None, "data.tiff", True),
        ("range", COG, "data.tif", False),
        ("range", COG.upper().replace("; ", ";"), "data.tif", False),
        ("range", "image/jp2", "data.jp2", False),
        ("range", None, "data.bin", False),
        ("spool", "image/tiff", "data.tif", False),
    ],
)
def test_only_ranged_tiffs_without_the_profile_are_noted(
    strategy: str, mime: str | None, data: str, *, noted: bool
) -> None:
    doc = {"href": "https://x/b", "type": mime}
    assert note(strategy, doc, data) == (NOTE if noted else "")

"""The FUSE binding: library choice and readdirplus (§10, §11)."""

from ctypes.util import find_library

import pytest

from stacfs._vendor import mfusepy


@pytest.mark.skipif(not find_library("fuse3"), reason="no libfuse 3")
def test_libfuse3_wins_when_installed() -> None:
    assert mfusepy.fuse_version_major == 3

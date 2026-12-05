"""Object-store reads through fsspec, and their errors as errnos (§9.3)."""

import os
from errno import EACCES, EIO, ENOENT
from pathlib import Path

import pytest

from stacfs.auth.storage import Storage
from stacfs.errors import StacError
from stacfs.net.relay import Relay
from stacfs.net.window import Window

DATA = b"0123456789"
STORE = Storage({})


@pytest.fixture
def url(tmp_path: Path) -> str:
    (tmp_path / "data.bin").write_bytes(DATA)
    return (tmp_path / "data.bin").as_uri()


def code(action: object) -> int:
    assert callable(action)
    with pytest.raises(StacError) as err:
        action()
    return err.value.code


def test_whole_reads_and_windows_within_the_limit(url: str) -> None:
    relay = Relay()
    assert relay.read(url, STORE, None, len(DATA)) == DATA
    assert relay.read(url, STORE, Window(2, 5), 3) == b"234"
    assert relay.size(url, STORE) == len(DATA)


def test_a_whole_read_beyond_the_limit_is_refused_before_reading(url: str) -> None:
    with pytest.raises(StacError) as err:
        Relay().read(url, STORE, None, len(DATA) - 1)
    assert err.value.code == EIO
    assert "larger than 9 bytes" in str(err.value)


def test_missing_refused_and_unreadable_objects(tmp_path: Path, url: str) -> None:
    relay = Relay()
    assert code(lambda: relay.read(f"{url}.gone", STORE, None, 99)) == ENOENT
    os.chmod(tmp_path / "data.bin", 0)
    if os.access(tmp_path / "data.bin", os.R_OK):
        pytest.skip("permissions do not apply to this user")
    assert code(lambda: relay.read(url, STORE, Window(0, 1), 1)) == EACCES
    assert code(lambda: relay.download(tmp_path.as_uri(), STORE, len, 99)) == EIO

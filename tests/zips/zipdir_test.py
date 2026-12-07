"""Zip products of ``met_nbs`` as ``product.zip/`` directories (§8.7, D34)."""

import io
import os
import stat as st
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from errno import EIO, ENOENT
from pathlib import Path

import pytest

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.backends.doc import Doc
from stacfs.config.zips import Zips
from stacfs.fs.stacfs import Stacfs
from stacfs.net.window import Window
from stacfs.nodes.mount import Mount
from stacfs.nodes.packed import Packed
from stacfs.providers.builtins import BUILTINS
from stacfs.zips.cache import ZipCache
from stacfs.zips.space import Space
from stacfs.zips.unzip import Unzip
from tests.fakes import Backend, Remote, logged, make
from tests.zips.packed import DEFLATED, STORED, pack
from tests.zips.rig import Net

URL = "https://nbs.example/S2A.zip"
KEY = "WWW:DOWNLOAD-1.0-http--download"
ITEM = "/nbs/Nice/S2A_1"
DIR = f"{ITEM}/product.zip"
MANIFEST = b"<manifest/>" * 50
BAND = bytes(range(256)) * 300
ZIP = pack(
    ("S2A.SAFE/manifest.safe", MANIFEST, DEFLATED),
    ("S2A.SAFE/GRANULE/B02.jp2", BAND, STORED),
    ("S2A.SAFE/../evil", b"x", STORED),
    ("README", b"read me\n", DEFLATED),
)


class Nbs(Backend):
    """Gives every item one zip asset."""

    def item(self, cid: str, iid: str) -> Doc | None:
        found = super().item(cid, iid)
        if found is None:
            return None
        asset = {"href": URL, "type": "application/zip", "file:size": len(ZIP)}
        return found | {"assets": {KEY: asset}}


@dataclass
class Zipped(Remote):
    """Answers ranges of ``data``; counts them."""

    data: bytes = ZIP
    asked: list[Window] = field(default_factory=list)

    def read(self, url: str, window: Window) -> bytes | None:
        assert url == URL
        self.asked.append(window)
        return self.data[window.start : window.stop]


@dataclass(frozen=True)
class Rig:
    """A mount whose ``nbs`` provider shows one zip, with its counters."""

    ops: Stacfs
    mount: Mount
    remote: Zipped
    net: Net


def rig(tmp_path: Path, data: bytes) -> Rig:
    remote = Zipped(data)
    net = Net({URL: data})
    cache = ZipCache(Space(tmp_path / "zips", Zips()), net, jump=1 << 20, retries=1)
    unzip = Unzip(remote.read, cache, ttl=60.0)
    base = make(tmp_path, remote=remote)
    nbs = replace(
        base.sources["nbs"],
        spec=replace(base.sources["nbs"].spec, rules=BUILTINS["nbs"].rules),
        backend=Nbs(),
        packed=Packed(unzip=unzip),
    )
    mount = replace(base, sources=dict(base.sources) | {"nbs": nbs})
    ops = Stacfs(
        mount, owner=(1, 2), mtime=7, close=unzip.close, invalidate=lambda _: None
    )
    return Rig(ops, mount, remote, net)


@pytest.fixture
def rigs(tmp_path: Path) -> Iterator[Callable[[bytes], Rig]]:
    """Build rigs over zip bytes; their zip caches close at teardown."""
    made: list[Rig] = []

    def build(data: bytes) -> Rig:
        made.append(rig(tmp_path / str(len(made)), data))
        return made[-1]

    yield build
    for each in made:
        each.ops.destroy("/")


@pytest.fixture
def zipped(rigs: Callable[[bytes], Rig]) -> Rig:
    return rigs(ZIP)


def names(ops: Stacfs, path: str) -> list[str]:
    return [name for name, _, _ in ops.readdir(path, 0)[2:]]


def errno(action: object) -> int | None:
    assert callable(action)
    with pytest.raises(FuseOSError) as err:
        action()
    return err.value.errno


def test_the_item_lists_the_zip_as_a_directory_without_a_request(
    zipped: Rig,
) -> None:
    entries = {n: a for n, a, _ in zipped.ops.readdir(ITEM, 0)[2:]}
    assert st.S_ISDIR(entries["product.zip"]["st_mode"])
    assert entries["product.zip"] == zipped.ops.getattr(DIR, None)
    assert not zipped.remote.asked


def test_one_tail_read_serves_every_listing_and_stat(zipped: Rig) -> None:
    assert names(zipped.ops, DIR) == ["S2A.SAFE", "README"]
    assert names(zipped.ops, f"{DIR}/S2A.SAFE") == ["manifest.safe", "GRANULE"]
    assert names(zipped.ops, f"{DIR}/S2A.SAFE/GRANULE") == ["B02.jp2"]
    band = zipped.ops.getattr(f"{DIR}/S2A.SAFE/GRANULE/B02.jp2", None)
    assert band["st_size"] == len(BAND)
    assert st.S_IMODE(band["st_mode"]) == 0o444
    assert len(zipped.remote.asked) == 1
    assert not zipped.net.asked


def test_listed_attributes_equal_getattr(zipped: Rig) -> None:
    for path in (DIR, f"{DIR}/S2A.SAFE", f"{DIR}/S2A.SAFE/GRANULE"):
        for name, attrs, _ in zipped.ops.readdir(path, 0)[2:]:
            assert attrs == zipped.ops.getattr(f"{path}/{name}", None), name


def test_unplain_members_are_counted_in_the_log_not_named(zipped: Rig) -> None:
    names(zipped.ops, DIR)
    text = logged(zipped.mount.log)
    assert f"{DIR}\t1 zip members are not listed" in text
    assert "evil" not in text


@pytest.mark.parametrize(
    "name",
    ["S2A.SAFE/evil", "S2A.SAFE/..", "nothing", "README/x", "S2A.SAFE/GRANULE/B03.jp2"],
)
def test_unlisted_names_do_not_exist(zipped: Rig, name: str) -> None:
    assert errno(lambda: zipped.ops.getattr(f"{DIR}/{name}", None)) == ENOENT


@pytest.mark.parametrize(
    ("name", "data"),
    [("S2A.SAFE/manifest.safe", MANIFEST), ("S2A.SAFE/GRANULE/B02.jp2", BAND)],
)
def test_members_read_byte_exact(zipped: Rig, name: str, data: bytes) -> None:
    path = f"{DIR}/{name}"
    fh = zipped.ops.open(path, os.O_RDONLY)
    assert zipped.ops.getattr(None, fh)["st_size"] == len(data)
    assert zipped.ops.read(path, len(data) + 9, 0, fh) == data
    assert zipped.ops.read(path, 5, 3, fh) == data[3:8]
    zipped.ops.release(path, fh)
    start = zipfile.ZipFile(io.BytesIO(ZIP)).getinfo(name).header_offset
    assert zipped.net.asked[0] == (URL, start)


def test_a_corrupt_member_fails_naming_it_and_the_zip_file(
    rigs: Callable[[bytes], Rig],
) -> None:
    at = ZIP.index(BAND)
    broken = rigs(ZIP[:at] + b"\xff" + ZIP[at + 1 :])
    path = f"{DIR}/S2A.SAFE/GRANULE/B02.jp2"
    fh = broken.ops.open(path, os.O_RDONLY)
    assert errno(lambda: broken.ops.read(None, 10, 0, fh)) == EIO
    broken.ops.release(None, fh)
    text = logged(broken.mount.log)
    assert "zip member S2A.SAFE/GRANULE/B02.jp2 of " in text
    assert f"{ITEM}/assets/" in text
    assert "/data.zip" in text
    assert URL not in text


def test_an_unreadable_zip_fails_and_names_the_zip_file(
    rigs: Callable[[bytes], Rig],
) -> None:
    broken = rigs(b"not a zip" * 100)
    assert errno(lambda: names(broken.ops, DIR)) == EIO
    assert errno(lambda: broken.ops.getattr(f"{DIR}/README", None)) == EIO
    text = logged(broken.mount.log)
    assert f"{ITEM}/assets/" in text
    assert "/data.zip: " in text
    assert URL not in text


def test_the_zip_stays_readable_under_assets(zipped: Rig) -> None:
    assets = f"{ITEM}/assets"
    (folder,) = names(zipped.ops, assets)
    assert "data.zip" in names(zipped.ops, f"{assets}/{folder}")
    assert "product.zip" not in [
        n for n, a, _ in zipped.ops.readdir(ITEM, 0) if st.S_ISREG(a.get("st_mode", 0))
    ]

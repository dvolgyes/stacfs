"""Item and asset listings stay exact for any assets and cache state (§11)."""

import tempfile
from dataclasses import replace
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as hs

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.backends.doc import Doc
from stacfs.fs.stacfs import Stacfs
from stacfs.net.measure import Measure
from stacfs.net.window import Window
from stacfs.nodes.folder import Folder
from tests.fakes import TIF, Backend, Remote, make, node

HOME = "/cdse/a%2Fb/S2A_1"

hrefs = hs.sampled_from([TIF, f"{TIF}?sig=x", "s3://eodata/x/B08.jp2", None])
sizes = hs.sampled_from([None, 7, 0, -1, True, "7"])
assets = hs.dictionaries(
    hs.sampled_from("abcde"),
    hs.fixed_dictionaries(
        {}, optional={"href": hrefs, "file:size": sizes, "type": hs.just("image/png")}
    ),
    max_size=4,
)
probes = hs.lists(hs.sampled_from(["size", "access"]), max_size=4)


class Holding(Backend):
    """Serves one item with the given assets."""

    def __init__(self, held: Doc) -> None:
        super().__init__()
        self.held = held

    def item(self, cid: str, iid: str) -> Doc | None:
        found = super().item(cid, iid)
        return None if found is None else found | {"assets": self.held}


class Counted(Remote):
    """Counts reads and size requests."""

    calls: int = 0

    def read(self, url: str, window: Window) -> bytes | None:
        self.calls += 1
        return super().read(url, window)

    def size(self, url: str) -> Measure:
        self.calls += 1
        return super().size(url)


def probe(ops: Stacfs, path: str) -> None:
    """Look ``path`` up, as a reader would; failures are part of the state."""
    try:
        ops.getattr(path, None)
    except FuseOSError:
        return


@settings(max_examples=60, deadline=None)
@given(held=assets, looked=hs.dictionaries(hs.sampled_from("abcde"), probes))
def test_sent_attributes_equal_getattr(held: Doc, looked: dict[str, list[str]]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        remote = Counted()
        base = make(Path(tmp), remote=remote)
        cdse = replace(base.sources["cdse"], backend=Holding(held))
        mount = replace(base, sources={**base.sources, "cdse": cdse})
        ops = Stacfs(
            mount, owner=(1, 2), mtime=7, close=lambda: None, invalidate=lambda _: None
        )
        for key, names in looked.items():
            for name in names:
                probe(ops, f"{HOME}/assets/{key}/{name}")
        for path in (HOME, f"{HOME}/assets", *(f"{HOME}/assets/{k}" for k in held)):
            folder = node(mount, path)
            assert isinstance(folder, Folder)
            before = remote.calls
            known = folder.known()
            assert remote.calls == before
            assert set(known) <= set(folder.names())
            for name, attrs, _ in ops.readdir(path, 0)[2:]:
                if "st_nlink" in attrs:
                    assert attrs == ops.getattr(f"{path}/{name}", None), (path, name)

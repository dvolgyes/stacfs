"""Result sets: page steps, the walk, merging, and the result files (§5)."""

import json
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from errno import EACCES, EIO

import pytest

from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Matched, Page
from stacfs.config.search import Search
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.paths.reserved import MAX_PAGE
from stacfs.query.bounds import Bounds
from stacfs.query.model import Query
from stacfs.results.advance import CYCLE, LAST, advance
from stacfs.results.context import context
from stacfs.results.count import count
from stacfs.results.cut import Cut
from stacfs.results.failure import Failure
from stacfs.results.geojson import geojson
from stacfs.results.outcome import Outcome
from stacfs.results.progress import Progress
from stacfs.results.registry import Results
from stacfs.results.resultset import ResultSet
from stacfs.results.status import status
from stacfs.results.tsv import tsv
from tests.fakes import Backend

QUERY = Query(limit=None)


def doc(num: int, **props: object) -> Doc:
    return {
        "id": f"i{num}",
        "collection": "c",
        "properties": props.copy(),
        "extra": num,
    }


def page(
    *ns: int,
    cursor: int | None = None,
    matched: int | None = None,
    kind: Matched = "unknown",
    notes: tuple[str, ...] = (),
) -> Page:
    nxt = None if cursor is None else Cursor(offset=cursor)
    return Page(tuple(doc(n) for n in ns), nxt, matched, kind, notes)


class Paged(Backend):
    """``total`` items in pages of ``size``; ``fail`` makes the next calls raise."""

    calls: int
    fail: list[StacError | Invalid]

    def __init__(self, total: int, size: int, *, delay: float = 0.0) -> None:
        super().__init__()
        self.total, self.size, self.delay = total, size, delay
        self.calls = 0
        self.fail = []

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.calls += 1
        time.sleep(self.delay)
        if self.fail:
            found = self.fail.pop(0)
            if isinstance(found, Invalid):
                return found
            raise found
        start = 0 if cursor is None else cursor.offset
        stop = min(start + self.size, self.total)
        nxt = Cursor(offset=stop) if stop < self.total else None
        items = tuple(doc(n) for n in range(start, stop))
        return Page(items, nxt, self.total, "exact")


def walk(
    backend: Paged, *, keep: int = 3, limit: int | None = None, steps: int = 100
) -> ResultSet:
    return ResultSet(
        backend.search, QUERY, Cut(keep, limit), walk=steps, clock=lambda: 1e9
    )


def test_advance_keeps_then_slims() -> None:
    got = advance(Progress(), page(0, 1, 2, cursor=3), Cut(2), 5.0)
    assert [d.get("extra") for d in got.items] == [0, 1, None]
    assert got.items[2] == {"id": "i2", "collection": "c"}
    assert got.more
    assert got.executed == 5.0
    later = advance(got, page(3, cursor=4), Cut(2), 9.0)
    assert later.executed == 5.0
    assert len(later.pages) == 2


def test_advance_limit_cuts_and_ends() -> None:
    got = advance(
        Progress(), page(0, 1, 2, cursor=3, notes=("x",)), Cut(5, limit=2), 0.0
    )
    assert [d["id"] for d in got.items] == ["i0", "i1"]
    assert not got.more
    assert got.pages[0].cursor is None
    assert not got.warnings


def test_advance_empty_later_page_ends_without_a_page() -> None:
    first = advance(Progress(failure=Failure(EIO, "x")), page(0, cursor=1), Cut(5), 0.0)
    assert first.failure is None
    end = advance(first, page(), Cut(5), 0.0)
    assert len(end.pages) == 1
    assert not end.more
    assert advance(Progress(), page(), Cut(5), 0.0).pages == (Page(()),)


def test_advance_cycle_and_notes_warn() -> None:
    first = advance(Progress(), page(0, cursor=1, notes=("capped",)), Cut(5), 0.0)
    assert first.warnings == ("capped",)
    again = advance(first, page(1, cursor=1), Cut(5), 0.0)
    assert not again.more
    assert again.warnings == ("capped", CYCLE)
    assert again.state == "partial"


def test_advance_last_page_ends() -> None:
    full = Progress(pages=(page(0),) * (MAX_PAGE - 1))
    got = advance(full, page(1, cursor=2), Cut(5), 0.0)
    assert not got.more
    assert got.warnings == (LAST,)


def test_head_reaches_keep_and_page_walks_on() -> None:
    backend = Paged(7, 2)
    found = walk(backend)
    assert len(found.head().items) == 4
    assert backend.calls == 2
    assert found.page(1) is found.progress.pages[0]
    assert backend.calls == 2
    last = found.page(4)
    assert last is not None
    assert [d["id"] for d in last.items] == ["i6"]
    assert found.page(5) is None
    assert backend.calls == 4
    assert found.head().state == "ok"


def test_limit_stops_the_walk() -> None:
    backend = Paged(100, 2)
    found = walk(backend, limit=3)
    assert [d["id"] for d in found.head().items] == ["i0", "i1", "i2"]
    assert found.page(3) is None
    assert backend.calls == 2


def test_walk_bound_is_eio_and_resumable() -> None:
    backend = Paged(100, 1)
    found = walk(backend, steps=3)
    with pytest.raises(StacError) as err:
        found.page(5)
    assert err.value.code == EIO
    assert "page 5 not reached" in err.value.message
    assert found.page(5) is not None


def test_transient_failure_is_recorded_then_retried() -> None:
    backend = Paged(3, 2)
    backend.fail += [StacError(EACCES, "refused", status=403)] * 2
    found = walk(backend)
    progress = found.head()
    assert progress.state == "error"
    assert progress.failure == Failure(EACCES, "refused", 403)
    with pytest.raises(StacError) as err:
        found.page(1)
    assert err.value.code == EACCES
    assert backend.calls == 2
    assert found.page(1) is not None
    assert found.progress.failure is None


def test_invalid_reply_ends_for_good() -> None:
    backend = Paged(3, 2)
    backend.fail.append(Invalid("no search"))
    found = walk(backend)
    assert found.head().failure == Failure(EIO, "no search")
    with pytest.raises(StacError):
        found.page(1)
    assert backend.calls == 1


def test_empty_and_conflicting_queries_send_nothing() -> None:
    backend = Paged(3, 2)
    empty = ResultSet(backend.search, Query(Bounds(ids=frozenset())), Cut(3), walk=5)
    assert empty.page(1) == Page((), None, 0, "exact")
    assert empty.page(2) is None
    bad = Query(conflicts=("sortby given twice",))
    broken = ResultSet(backend.search, bad, Cut(3), walk=5)
    assert broken.head().failure == Failure(EIO, "sortby given twice")
    assert backend.calls == 0


def test_walk_is_single_flight() -> None:
    backend = Paged(10, 2, delay=0.02)
    found = walk(backend, keep=6)
    threads = [threading.Thread(target=found.head) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert backend.calls == 3
    assert len(found.progress.items) == 6


@pytest.mark.parametrize(
    ("total", "size", "limit", "most", "listed"),
    [
        (7, 2, None, 10, 4),
        (7, 2, 3, 10, 2),
        (0, 2, None, 10, 1),
        (100, 2, None, 10, 2),
    ],
)
def test_listed_pages(
    total: int, size: int, limit: int | None, most: int, listed: int
) -> None:
    assert walk(Paged(total, size), limit=limit).listed(most) == listed


def outcome(*parts: tuple[str, Progress], keep: int = 10) -> Outcome:
    return Outcome(QUERY, "mine", parts, keep)


def test_outcome_states_and_counts() -> None:
    ok = Progress(pages=(page(0, 1, matched=5, kind="exact"),), executed=1e9)
    rough = Progress(pages=(page(2, matched=3, kind="estimate"),))
    failed = Progress(failure=Failure(EACCES, "refused", 403))
    assert outcome().state == "pending"
    assert outcome(("a", ok)).state == "ok"
    assert outcome(("a", ok)).matched() == (5, "exact")
    assert outcome(("a", ok), ("b", rough)).matched() == (8, "estimate")
    assert outcome(("a", ok), ("b", failed)).matched() == (None, "unknown")
    assert outcome(("a", ok), ("b", failed)).state == "partial"
    with pytest.raises(StacError) as err:
        outcome(("b", failed)).hits()
    assert err.value.code == EACCES
    assert [h[1]["id"] for h in outcome(("a", ok), ("b", rough), keep=2).hits()] == [
        "i0",
        "i1",
    ]


FIRST = Page(
    (doc(0, **{"datetime": "2024-01-01T00:00:00Z", "eo:cloud_cover": 3.5}),),
    None,
    1,
    "exact",
)
DONE = outcome(("pc", Progress(pages=(FIRST,), more=False, executed=0.0)))


def test_count_is_the_match_or_unknown() -> None:
    assert count(DONE) == b"1\n"
    assert count(outcome(("pc", Progress(pages=(page(0),))))) == b"unknown\n"


def test_tsv_has_a_header_then_ranked_rows() -> None:
    header, row = tsv(DONE).decode().splitlines()
    assert header.split("\t")[:5] == [
        "rank",
        "provider",
        "collection",
        "id",
        "datetime",
    ]
    assert row.split("\t")[:6] == ["1", "pc", "c", "i0", "2024-01-01T00:00:00Z", "3.5"]


def test_tsv_has_the_configured_columns() -> None:
    chosen = replace(DONE, columns=("gsd", "eo:cloud_cover", "x:none"))
    header, row = tsv(chosen).decode().splitlines()
    assert header.split("\t")[5:] == ["gsd", "eo:cloud_cover", "x:none"]
    assert row.split("\t")[5:] == ["", "3.5", ""]


def test_context_and_geojson() -> None:
    assert json.loads(context(DONE)) == {
        "matched": 1,
        "matched_kind": "exact",
        "returned": 1,
        "limit": None,
        "truncated": False,
    }
    assert json.loads(geojson(DONE))["features"][0]["id"] == "i0"


def test_status_of_a_done_query() -> None:
    state = json.loads(status(DONE))
    assert state["state"] == "ok"
    assert state["executed_at"] == "1970-01-01T00:00:00Z"
    assert state["request"]["providers"] == {"pc": "ok"}
    assert state["error"] is None


def test_status_names_the_failing_provider() -> None:
    failed = outcome(("pc", Progress(failure=Failure(EIO, "x", 500))))
    assert json.loads(status(failed))["error"] == {
        "provider": "pc",
        "message": "x",
        "status": 500,
    }


def test_tsv_cells_are_clean() -> None:
    odd: Doc = {
        "id": "a\tb" + chr(0x202E),
        "collection": "c",
        "properties": {"platform": ["x"]},
    }
    done = outcome(("pc", Progress(pages=(Page((odd,)),))))
    row = tsv(done).decode().splitlines()[1].split("\t")
    assert row[3] == "a?b?"
    assert row[6] == '["x"]'


@pytest.mark.parametrize(
    ("props", "assets", "cells"),
    [
        (
            {"gsd": 30, "proj:code": "EPSG:4326"},
            {"a": {"gsd": 10}},
            ["30", "EPSG:4326"],
        ),
        (
            {"proj:epsg": 32633},
            {"a": {"gsd": 60}, "b": {"gsd": 10}},
            ["10", "EPSG:32633"],
        ),
        ({"proj:epsg": None}, {"a": {"gsd": 0.5}, "b": {}}, ["0.5", ""]),
        ({"proj:epsg": "32633"}, {"a": {"gsd": True}, "b": {"gsd": -1}}, ["", ""]),
        ({"proj:epsg": True}, "not assets", ["", ""]),
    ],
)
def test_tsv_falls_back_to_epsg_and_the_finest_asset_gsd(
    props: dict[str, object], assets: object, cells: list[str]
) -> None:
    item = doc(0, **props) | {"assets": assets}
    done = outcome(("pc", Progress(pages=(Page((item,)),))))
    assert tsv(done).decode().splitlines()[1].split("\t")[7:] == cells


@pytest.mark.parametrize(
    ("total", "keep", "limit", "truncated"),
    [
        (3, 3, None, False),
        (7, 3, None, True),
        (5, 5, 5, False),
        (5, 5, 2, True),
        (5, 2, 5000, True),
    ],
)
def test_context_tells_whether_items_were_left_out(
    total: int, keep: int, limit: int | None, truncated: bool
) -> None:
    found = walk(Paged(total, 2), keep=keep, limit=limit).head()
    got = json.loads(context(outcome(("pc", found), keep=keep)))
    assert got["truncated"] is truncated


def test_merged_providers_beyond_keep_are_truncated() -> None:
    whole = walk(Paged(2, 2), keep=3).head()
    assert not json.loads(context(outcome(("a", whole), keep=3)))["truncated"]
    assert json.loads(context(outcome(("a", whole), ("b", whole), keep=3)))["truncated"]


def test_from_page_two_the_next_page_is_reached_in_the_background() -> None:
    backend = Paged(7, 2)
    jobs: list[Callable[[], None]] = []
    results = Results(Search(items=2), ttl=60.0, run=jobs.append)
    found = results.get("p", backend, QUERY)
    assert results.page(found, 1) == page(0, 1, cursor=2, matched=7, kind="exact")
    assert not jobs
    _ = results.page(found, 2)
    assert len(jobs) == 1
    assert backend.calls == 2
    jobs.pop()()
    assert backend.calls == 3
    assert len(found.progress.pages) == 3
    _ = results.page(found, 3)
    assert backend.calls == 3
    jobs.pop()()
    assert len(found.progress.pages) == 4
    _ = results.page(found, 4)
    _ = results.page(found, 2)
    assert not jobs


def test_a_failed_background_page_is_retried_by_its_lookup() -> None:
    backend = Paged(7, 2)
    jobs: list[Callable[[], None]] = []
    results = Results(Search(items=2), ttl=60.0, run=jobs.append)
    found = results.get("p", backend, QUERY)
    _ = results.page(found, 2)
    backend.fail.append(StacError(EIO, "down"))
    jobs.pop()()
    assert found.progress.state == "partial"
    third = results.page(found, 3)
    assert third is not None
    assert [d["id"] for d in third.items] == ["i4", "i5"]
    assert found.progress.failure is None

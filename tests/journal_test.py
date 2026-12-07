"""A bounded list of lines, read by byte range without a rebuild (§12)."""

import pytest

from stacfs.journal import Journal


def filled(size: int, count: int) -> Journal:
    journal = Journal(size)
    for n in range(count):
        journal.append(f"line {n}\n".encode())
    return journal


def test_a_snapshot_holds_the_kept_lines() -> None:
    assert bytes(filled(3, 5).snapshot()) == b"line 2\nline 3\nline 4\n"


def test_a_snapshot_does_not_grow_with_later_lines() -> None:
    journal = filled(10, 2)
    before = journal.snapshot()
    journal.append(b"late\n")
    assert bytes(before) == b"line 0\nline 1\n"
    assert len(before) == 14
    assert bytes(journal.snapshot()).endswith(b"late\n")


@pytest.mark.parametrize(
    ("first", "last"), [(0, 3), (4, 10), (6, 7), (13, 99), (14, 20)]
)
def test_a_slice_matches_the_joined_lines(first: int, last: int) -> None:
    snapshot = filled(10, 2).snapshot()
    assert snapshot[first:last] == b"line 0\nline 1\n"[first:last]


def test_slices_stay_right_across_many_drops() -> None:
    journal = filled(3, 5000)
    snapshot = journal.snapshot()
    whole = b"line 4997\nline 4998\nline 4999\n"
    assert bytes(snapshot) == whole
    assert [snapshot[n : n + 4] for n in range(0, len(whole), 4)] == [
        whole[n : n + 4] for n in range(0, len(whole), 4)
    ]


def test_dropped_lines_read_as_empty() -> None:
    journal = filled(2, 2)
    old = journal.snapshot()
    for n in range(4):
        journal.append(f"new {n}\n".encode())
    assert old[0:5] == b""


def test_an_empty_journal_has_an_empty_snapshot() -> None:
    snapshot = Journal(5).snapshot()
    assert len(snapshot) == 0
    assert snapshot[0:10] == b""


def test_a_journal_keeps_at_least_one_line() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        Journal(0)

"""The registry of written-form query directories (§6.2, §6.3)."""

from stacfs.search.queries import Queries

COLL = ("cdse", "a%2Fb")
MINE = (*COLL, "?q=mine")


def test_add_lists_with_the_typed_alias_in_order() -> None:
    queries = Queries(most=5)
    assert queries.add((*COLL, "?search=b")) == "added"
    assert queries.add(MINE) == "added"
    assert queries.add(MINE) == "exists"
    assert queries.children(COLL) == ["?search=b", "?q=mine"]
    assert not queries.children(("cdse",))


def test_add_above_the_limit_is_full() -> None:
    queries = Queries(most=1)
    assert queries.add(MINE) == "added"
    assert queries.add((*COLL, "?q=other")) == "full"
    assert queries.remove(MINE)
    assert queries.add((*COLL, "?q=other")) == "added"


def test_commit_and_clear() -> None:
    queries = Queries(most=5)
    assert not queries.commit(MINE, b"{}")
    queries.add(MINE)
    found = queries.find(MINE)
    assert found is not None
    assert found.data is None
    assert queries.commit(MINE, b'{"limit": 2}')
    found = queries.find(MINE)
    assert found is not None
    assert found.data == b'{"limit": 2}'
    assert queries.commit(MINE, None)
    found = queries.find(MINE)
    assert found is not None
    assert found.data is None


def test_remove_takes_nested_directories_along() -> None:
    queries = Queries(most=5)
    queries.add(MINE)
    queries.add((*MINE, "?q=inner"))
    queries.add((*COLL, "?q=minefield"))
    assert queries.remove(MINE)
    assert not queries.remove(MINE)
    assert queries.find((*MINE, "?q=inner")) is None
    assert queries.children(COLL) == ["?q=minefield"]


def test_stamps_increase_within_one_clock_tick() -> None:
    queries = Queries(most=5, clock=lambda: 7)
    queries.add(MINE)
    queries.add((*MINE, "?q=inner"))
    queries.commit(MINE, b"{}")
    assert queries.stamp((*MINE, "?q=inner", "count.txt")) == 9
    queries.commit((*MINE, "?q=inner"), b"{}")
    assert queries.stamp((*MINE, "?q=inner")) == 10
    assert queries.stamp(MINE) == 9
    assert queries.stamp(COLL) == 0


def test_below_holds_the_directory_and_those_inside_it() -> None:
    queries = Queries(most=5)
    inner = (*MINE, "?q=inner")
    for path in (MINE, inner, (*COLL, "?q=minefield")):
        queries.add(path)
    assert queries.below(MINE) == [MINE, inner]
    assert queries.below(inner) == [inner]
    assert not queries.below((*COLL, "?q=none"))

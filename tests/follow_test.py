"""The ``next`` link of a STAC response as a cursor (§5.1, D20)."""

import pytest

from stacfs.backends.cursor import Cursor
from stacfs.backends.follow import follow

API = "https://api.example/v1"
NEXT = f"{API}/search"
SENT = '{"limit":5}'


def cursor(*links: object) -> Cursor | str | None:
    return follow({"links": list(links)}, API, SENT)


def test_the_first_next_link_counts() -> None:
    first = {"rel": "next", "href": f"{NEXT}?p=2"}
    found = cursor(
        "x", {"rel": "self", "href": API}, first, {"rel": "next", "href": NEXT}
    )
    assert found == Cursor(f"{NEXT}?p=2")


@pytest.mark.parametrize(
    "link",
    [
        {"rel": "next"},
        {"rel": "next", "href": 7},
        {"rel": "next", "href": NEXT, "method": "PUT"},
    ],
)
def test_an_unusable_next_link_gives_a_reason(link: object) -> None:
    assert cursor(link) == "a next link that is not usable"


@pytest.mark.parametrize(
    ("extra", "body"),
    [
        ({}, SENT),
        ({"body": {"token": "t"}}, '{"token":"t"}'),
        ({"body": {"token": "t"}, "merge": True}, '{"limit":5,"token":"t"}'),
        ({"body": {"limit": 9}, "merge": True}, '{"limit":9}'),
    ],
)
def test_a_post_link_body_replaces_or_merges(
    extra: dict[str, object], body: str
) -> None:
    link = {"rel": "next", "href": NEXT, "method": "post"} | extra
    assert cursor(link) == Cursor(NEXT, "POST", body)


def test_no_links_and_no_next_link_give_none() -> None:
    assert follow({}, API, None) is None
    assert follow({"links": "x"}, API, None) is None
    assert cursor({"rel": "prev", "href": NEXT}) is None

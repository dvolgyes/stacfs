"""Address categories, and the category of a provider root (§9.3)."""

from pathlib import Path

import pytest

from stacfs.invalid import Invalid
from stacfs.net.category import category
from stacfs.net.reach import Reach, reachable
from stacfs.net.rooted import rooted


@pytest.mark.parametrize(
    ("ip", "found"),
    [
        ("8.8.8.8", Reach.PUBLIC),
        ("2606:4700::1111", Reach.PUBLIC),
        ("::ffff:8.8.8.8", Reach.PUBLIC),
        ("10.1.2.3", Reach.PRIVATE),
        ("172.16.0.1", Reach.PRIVATE),
        ("172.31.255.254", Reach.PRIVATE),
        ("192.168.1.1", Reach.PRIVATE),
        ("fd00::1", Reach.PRIVATE),
        ("::ffff:192.168.1.1", Reach.PRIVATE),
        ("127.0.0.1", Reach.LOOPBACK),
        ("127.8.9.10", Reach.LOOPBACK),
        ("0.0.0.0", Reach.LOOPBACK),
        ("::1", Reach.LOOPBACK),
        ("::ffff:127.0.0.1", Reach.LOOPBACK),
        ("172.32.0.1", Reach.PUBLIC),
        ("169.254.169.254", None),
        ("fe80::1%eth0", None),
        ("100.64.0.1", None),
        ("224.0.0.1", None),
        ("ff02::1", None),
        ("240.0.0.1", None),
        ("::", None),
    ],
)
def test_category(ip: str, found: Reach | None) -> None:
    assert category(ip) is found


@pytest.mark.parametrize(
    ("reach", "scheme", "found"),
    [
        (Reach.PUBLIC, "https", {Reach.PUBLIC}),
        (Reach.PRIVATE, "https", {Reach.PUBLIC, Reach.PRIVATE}),
        (Reach.LOOPBACK, "https", set(Reach)),
        (Reach.PUBLIC, "http", set()),
        (Reach.PRIVATE, "http", {Reach.PRIVATE}),
        (Reach.LOOPBACK, "http", {Reach.PRIVATE, Reach.LOOPBACK}),
        (Reach.LOOPBACK, "ftp", set()),
    ],
)
def test_a_category_reaches_itself_and_the_categories_below(
    reach: Reach, scheme: str, found: set[Reach]
) -> None:
    assert reachable(reach, scheme) == found


class Resolver:
    """Answers names from a table; records each name asked."""

    names: dict[str, list[str]]
    asked: list[str]

    def __init__(self, names: dict[str, list[str]]) -> None:
        self.names = names
        self.asked = []

    def __call__(self, host: str) -> list[str]:
        self.asked.append(host)
        return self.names.get(host, [])


def table(**names: list[str]) -> Resolver:
    return Resolver(names)


@pytest.mark.parametrize(
    ("url", "found"),
    [
        ("https://stac.example/c.json", Reach.PUBLIC),
        ("http://nas.lan/c.json", Reach.PRIVATE),
        ("https://nas.lan/c.json", Reach.PRIVATE),
        ("http://localhost:8000/c.json", Reach.LOOPBACK),
        ("http://192.168.1.5/c.json", Reach.PRIVATE),
        ("http://127.0.0.1:8000/c.json", Reach.LOOPBACK),
        ("http://0.0.0.0:8000/c.json", Reach.LOOPBACK),
        ("http://[::1]:8000/c.json", Reach.LOOPBACK),
        ("s3://bucket/c.json", Reach.PUBLIC),
        ("gs://bucket/c.json", Reach.PUBLIC),
    ],
)
def test_a_root_url_has_the_highest_category_of_its_addresses(
    url: str, found: Reach
) -> None:
    resolve = table(
        **{
            "stac.example": ["8.8.8.8"],
            "nas.lan": ["192.168.1.5", "2a00:1450::5", "fe80::5"],
            "localhost": ["127.0.0.1", "::1"],
        }
    )
    assert rooted(url, resolve) is found


def test_a_local_root_file_is_loopback() -> None:
    resolve = table()
    assert rooted(Path("/data/catalog.json"), resolve) is Reach.LOOPBACK
    assert not resolve.asked


def test_an_object_store_root_is_not_resolved() -> None:
    resolve = table()
    assert rooted("s3://bucket/c.json", resolve) is Reach.PUBLIC
    assert not resolve.asked


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("https://nowhere.example/c.json", "nowhere.example does not resolve"),
        ("https://meta.example/c.json", "meta.example resolves to no usable address"),
        ("http://stac.example/c.json", "http is only for loopback and private roots"),
        ("http://169.254.169.254/c.json", "no usable address"),
        ("ftp://stac.example/c.json", "scheme ftp is not allowed"),
    ],
)
def test_a_root_that_cannot_be_used_refuses_the_mount(url: str, reason: str) -> None:
    resolve = table(
        **{"stac.example": ["8.8.8.8"], "meta.example": ["169.254.169.254"]}
    )
    found = rooted(url, resolve)
    assert isinstance(found, Invalid)
    assert reason in found.reason

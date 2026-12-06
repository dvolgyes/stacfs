"""Object listings that give the sizes of an item's data files in one request (§8.3)."""

from errno import EIO

import pytest

from stacfs.errors import StacError
from stacfs.net.listed import sizes
from stacfs.net.listing import Listing
from stacfs.net.listings import listings

AZ = "https://acct.blob.core.windows.net/cont"
AZURE = (
    "﻿<?xml version='1.0' encoding='utf-8'?>"
    "<EnumerationResults ContainerName='cont'><Prefix>p/</Prefix><Blobs>"
    "<Blob><Name>p/a b.tif</Name><Properties><Content-Length>11</Content-Length>"
    "</Properties></Blob>"
    "<Blob><Name>p/q/c.tif</Name><Properties><Content-Length>22</Content-Length>"
    "</Properties></Blob>"
    "<Blob><Name>p/bad.tif</Name><Properties><Content-Length>-1</Content-Length>"
    "</Properties></Blob>"
    "</Blobs><NextMarker>x</NextMarker></EnumerationResults>"
).encode()
S3 = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
    b"<Name>bucket</Name><IsTruncated>false</IsTruncated>"
    b"<Contents><Key>k/a.tif</Key><Size>7</Size></Contents>"
    b"<Contents><Key>k/b&amp;c.tif</Key><Size>8</Size></Contents>"
    b"</ListBucketResult>"
)


def test_azure_siblings_list_their_common_directory() -> None:
    urls = [f"{AZ}/p/q/c.tif", f"{AZ}/p/a%20b.tif", f"{AZ}/p/q/d.tif"]
    assert listings(urls) == [
        Listing(
            f"{AZ}?restype=container&comp=list&maxresults=1000&prefix=p/",
            "acct.blob.core.windows.net/cont",
            {"p/q/c.tif": urls[0], "p/a b.tif": urls[1], "p/q/d.tif": urls[2]},
        )
    ]


@pytest.mark.parametrize(
    ("urls", "url", "root"),
    [
        (
            ["s3://bucket/k/a.tif", "s3://bucket/k/b.tif"],
            "s3://bucket/?list-type=2&max-keys=1000&prefix=k/",
            "bucket",
        ),
        (
            [
                "https://bkt.s3.us-west-2.amazonaws.com/k/a.tif",
                "https://bkt.s3.us-west-2.amazonaws.com/k/b.tif",
            ],
            "https://bkt.s3.us-west-2.amazonaws.com/?list-type=2&max-keys=1000&prefix=k/",
            "bkt.s3.us-west-2.amazonaws.com",
        ),
        (
            [
                "https://s3.us-west-2.amazonaws.com/b.c/k/a.tif",
                "https://s3.us-west-2.amazonaws.com/b.c/k/b.tif",
            ],
            "https://s3.us-west-2.amazonaws.com/b.c/?list-type=2&max-keys=1000&prefix=k/",
            "s3.us-west-2.amazonaws.com/b.c",
        ),
    ],
)
def test_s3_siblings_list_their_common_directory(
    urls: list[str], url: str, root: str
) -> None:
    assert listings(urls) == [
        Listing(url, root, {"k/a.tif": urls[0], "k/b.tif": urls[1]})
    ]


def test_each_store_lists_its_own_siblings() -> None:
    urls = [
        f"{AZ}/p/a.tif",
        "s3://bucket/k/a.tif",
        f"{AZ}/p/b.tif",
        "https://data.example/p/c.tif",
    ]
    assert [x.names for x in listings(urls)] == [
        {"p/a.tif": urls[0], "p/b.tif": urls[2]}
    ]


@pytest.mark.parametrize(
    "urls",
    [
        [f"{AZ}/p/a.tif"],
        [f"{AZ}/a.tif", f"{AZ}/b.tif"],
        [f"{AZ}/p/a.tif?sig=x", f"{AZ}/p/b.tif"],
        [f"{AZ}/p/a.tif", "https://acct.blob.core.windows.net/other/p/b.tif"],
        ["https://data.example/p/a.tif", "https://data.example/p/b.tif"],
    ],
)
def test_no_listing_without_two_siblings_under_one_directory(urls: list[str]) -> None:
    assert not listings(urls)


def test_azure_reply_gives_names_and_sizes() -> None:
    assert sizes(AZURE) == {"p/a b.tif": 11, "p/q/c.tif": 22}


def test_s3_reply_gives_keys_and_sizes() -> None:
    assert sizes(S3) == {"k/a.tif": 7, "k/b&c.tif": 8}


@pytest.mark.parametrize(
    "body",
    [
        b'<!DOCTYPE x [<!ENTITY e "y">]><x><Contents><Key>&e;</Key></Contents></x>',
        b"<ListBucketResult><Contents><Key>k",
    ],
)
def test_a_reply_with_a_dtd_or_bad_xml_is_refused(body: bytes) -> None:
    with pytest.raises(StacError) as caught:
        sizes(body)
    assert caught.value.code == EIO

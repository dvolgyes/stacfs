"""Queries: path form, written form, canonical key, inheritance (§6)."""

import json

import pytest

from stacfs.invalid import Invalid
from stacfs.query.body import body
from stacfs.query.filter import Filter
from stacfs.query.model import Query
from stacfs.query.segment import Segment


def segment(text: str) -> Segment:
    parsed = Segment.parse(text)
    assert not isinstance(parsed, Invalid), parsed
    return parsed


def q(text: str) -> Query:
    parsed = segment(text).query
    assert parsed is not None
    return parsed


def written(data: bytes) -> Query:
    parsed = body(data)
    assert not isinstance(parsed, Invalid), parsed
    return parsed


def test_alias_order_and_name_do_not_change_the_key() -> None:
    a = q("?q=bbox=1,2,3,4&eo:cloud_cover@lt=20")
    b = q("?search=:eo:cloud_cover@lt=20&bbox=1,2,3,4")
    c = q("?q=berlin:bbox=1,2,3,4&eo:cloud_cover@lt=20")
    assert a.key() == b.key() == c.key()


DISTINCT = [
    b"{}",
    b'{"sortby": [{"field": "a", "direction": "asc"}]}',
    b'{"sortby": [{"field": "a", "direction": "desc"}]}',
    b'{"filter": {"op": "=", "args": [{"property": "a"}, 1]}}',
    b'{"filter": {"op": "=", "args": [{"property": "a"}, 2]}}',
    b'{"query": {"a": {"eq": 1}}}',
    b'{"fields": {"include": ["id"]}}',
    b'{"intersects": {"type": "Point", "coordinates": [1, 2]}}',
]


def test_different_queries_have_different_keys() -> None:
    queries = [written(data) for data in DISTINCT]
    sortby = written(b'{"sortby": [{"field": "b", "direction": "asc"}]}')
    queries.append(queries[1] & sortby)
    assert queries[-1].conflicts
    keys = [query.key() for query in queries]
    assert len(set(keys)) == len(keys)


def test_nested_segments_equal_one_segment() -> None:
    joined = q("?q=bbox=1,2,3,4&datetime=2024-01-01..2024-02-01")
    nested = q("?q=bbox=1,2,3,4") & q("?q=datetime=2024-01-01..2024-02-01")
    assert joined.key() == nested.key()


def test_path_and_written_forms_share_a_key() -> None:
    path = q("?q=bbox=1,2,3,4&collections=s2&limit=5&sortby=-datetime")
    form = written(
        json.dumps(
            {
                "bbox": [1, 2, 3, 4],
                "collections": ["s2"],
                "limit": 5,
                "sortby": [{"field": "datetime", "direction": "desc"}],
            }
        ).encode()
    )
    assert path.key() == form.key()


def test_name_or_property_rule() -> None:
    named = segment("?q=eo:cloud_cover@lt=20")
    assert named.name == "eo"
    assert named.query is not None
    assert named.query.filters == (Filter("cloud_cover", "lt", 20),)
    plain = segment("?q=:eo:cloud_cover@lt=20")
    assert plain.name is None
    assert plain.query is not None
    assert plain.query.filters == (Filter("eo:cloud_cover", "lt", 20),)


@pytest.mark.parametrize(
    ("raw", "value"),
    [
        ("20", 20),
        ("20.0", 20),
        ("2.5", 2.5),
        ("true", True),
        ("0042", "0042"),
        ("sentinel-2a", "sentinel-2a"),
        ("%220042%22", "0042"),
        ("NaN", "NaN"),
        ("[1]", "[1]"),
    ],
)
def test_value_typing(raw: str, value: object) -> None:
    assert q(f"?q=:p@eq={raw}").filters[0].value == value


def test_written_form_segment() -> None:
    seg = segment("?q=mine")
    assert (seg.name, seg.query) == ("mine", None)


@pytest.mark.parametrize(
    "text",
    [
        "?q=",
        "?q=name:",
        "?q=bbox=1,2,3,4&bbox=1,2,3,4",
        "?q=limit=1&limit=2",
        "?q=no key",
        "?q=foo=1",
        "?q=:p@like=1",
        "?q=bbox=1,2,3",
        "?q=bbox=3,2,1,4",
        "?q=bbox=a,2,3,4",
        "?q=datetime=2024-02-01..2024-01-01",
        "?q=datetime=..",
        "?q=datetime=yesterday",
        "?q=limit=0",
        "?q=limit=-1",
        "?q=sortby=+",
        "?q=ids=a,,b",
        "?q=:n@in=1,,2",
        "?q=filter=",
        "?q==1",
    ],
)
def test_malformed_segments(text: str) -> None:
    assert isinstance(Segment.parse(text), Invalid)


def test_percent_decoding_of_list_items() -> None:
    assert q("?q=ids=a%2Cb,c%26d").bounds.ids == frozenset({"a,b", "c&d"})


def test_bbox_intersection_and_disjoint_is_empty() -> None:
    both = q("?q=bbox=0,0,10,10") & q("?q=bbox=5,5,20,20")
    assert both.bounds.bbox is not None
    assert both.bounds.bbox.values == (5, 5, 10, 10)
    assert not both.empty
    assert (q("?q=bbox=0,0,1,1") & q("?q=bbox=5,5,6,6")).empty


def test_bbox_with_heights_meets_flat_bbox() -> None:
    both = q("?q=bbox=0,0,-5,10,10,5") & q("?q=bbox=5,5,20,20")
    assert both.bounds.bbox is not None
    assert both.bounds.bbox.values == (5, 5, 10, 10)


def test_datetime_intersection() -> None:
    both = q("?q=datetime=2024-01-01..") & q("?q=datetime=..2024-03-01")
    assert (
        both.canonical()["datetime"]
        == "2024-01-01T00:00:00Z/2024-03-01T23:59:59.999999Z"
    )
    assert (q("?q=datetime=2024-01-01") & q("?q=datetime=2024-02-01")).empty


def test_set_intersection_and_smallest_limit() -> None:
    both = q("?q=collections=a,b&limit=10") & q("?q=collections=b,c&limit=3")
    assert both.bounds.collections == frozenset({"b"})
    assert both.limit == 3
    assert (q("?q=ids=a") & q("?q=ids=b")).empty


def test_second_sortby_is_a_conflict() -> None:
    assert (q("?q=sortby=a") & q("?q=sortby=b")).conflict == "sortby given twice"


def test_second_intersects_is_a_conflict() -> None:
    shape = b'{"intersects": {"type": "Point", "coordinates": [0, 0]}}'
    other = b'{"intersects": {"type": "Point", "coordinates": [1, 1]}}'
    assert (written(shape) & written(other)).conflict == "intersects given twice"


@pytest.mark.parametrize(
    "data",
    [
        b"not json",
        b"[]",
        b'{"unknown": 1}',
        b'{"limit": 0}',
        b'{"limit": true}',
        b'{"bbox": [1, 2]}',
        b'{"datetime": 5}',
        b'{"collections": "a"}',
        b'{"sortby": [{"field": "a", "direction": "up"}]}',
        b'{"filter": 5}',
        b'{"query": []}',
        b'{"datetime": "2024-02-01/2024-01-01"}',
        b'{"bbox": [1, 2, 1e999, 4]}',
        b'{"bbox": [1, 2, 3, 100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000]}',
        b'{"bbox": [1, 2, 3, NaN]}',
        b'{"sortby": [{"field": "a", "direction": []}]}',
        b'{"sortby": []}',
        b'{"sortby": "a"}',
        b'{"sortby": ["a"]}',
        b'{"sortby": [{"field": ""}]}',
        b'{"filter": "a = 1", "filter-lang": "cql2-json"}',
        b'{"filter-lang": []}',
    ],
)
def test_invalid_bodies(data: bytes) -> None:
    assert isinstance(body(data), Invalid)


def test_written_datetime_and_filter() -> None:
    parsed = written(b'{"datetime": "2024-01-01T00:00:00Z/..", "filter": "a = 1"}')
    out = parsed.search_body()
    assert out["datetime"] == "2024-01-01T00:00:00Z/.."
    assert out["filter"] == "(a = 1)"


def test_cql2_text_rendering() -> None:
    parsed = q("?q=:p@eq=x&n@in=1,2&z@ne=null&s@eq=it's")
    assert parsed.cql2_text() == (
        """"n" IN (1, 2) AND "p" = 'x' AND "s" = 'it''s' AND "z" IS NOT NULL"""
    )


def test_written_sortby_direction_defaults_to_asc() -> None:
    assert written(b'{"sortby": [{"field": "a"}]}').sortby == (("a", "asc"),)


def test_search_body_of_a_path_query() -> None:
    assert q("?q=:a@lt=2&limit=5&sortby=-datetime").search_body() == {
        "limit": 5,
        "filter-lang": "cql2-text",
        "filter": '"a" < 2',
        "sortby": [{"field": "datetime", "direction": "desc"}],
    }


def test_cql2_text_booleans() -> None:
    assert q("?q=:b@eq=true&c@eq=false").cql2_text() == '"b" = TRUE AND "c" = FALSE'


def test_cql2_json_null_tests_and_lists() -> None:
    parsed = written(b'{"filter": {"op": "=", "args": [{"property": "a"}, 1]}}')
    out = (parsed & q("?q=:z@eq=null&n@in=1,2&y@ne=null")).search_body()["filter"]
    assert isinstance(out, dict)
    assert out["args"][1:] == [
        {"op": "in", "args": [{"property": "n"}, [1, 2]]},
        {"op": "not", "args": [{"op": "isNull", "args": [{"property": "y"}]}]},
        {"op": "isNull", "args": [{"property": "z"}]},
    ]


def test_cql2_json_rendering_with_written_json() -> None:
    parsed = written(b'{"filter": {"op": "=", "args": [{"property": "a"}, 1]}}')
    out = (parsed & q("?q=:b@lt=2")).search_body()
    assert out["filter-lang"] == "cql2-json"
    assert out["filter"] == {
        "op": "and",
        "args": [
            {"op": "=", "args": [{"property": "a"}, 1]},
            {"op": "<", "args": [{"property": "b"}, 2]},
        ],
    }

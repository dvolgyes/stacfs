"""Property comparisons of the path form: ``{prop}@{op}={value}`` (§6.2)."""

import json
from dataclasses import dataclass
from types import MappingProxyType
from typing import Self
from urllib.parse import unquote

from stacfs.invalid import Invalid
from stacfs.query.scalar import Scalar, Value, scalar

_SYMBOLS = MappingProxyType(
    {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
)
OPS = frozenset({*_SYMBOLS, "in"})


@dataclass(frozen=True)
class Filter:
    """One property comparison.

    :ivar prop: The property name.
    :ivar op: One of ``eq``, ``ne``, ``lt``, ``le``, ``gt``, ``ge``, and ``in``.
    :ivar value: A JSON scalar; a tuple of scalars for ``in``.
    """

    prop: str
    op: str
    value: Value

    @classmethod
    def parse(cls, key: str, raw: str) -> Self | Invalid:
        """Parse ``{prop}@{op}`` and its percent-encoded value.

        ``in`` takes a comma list; each item is decoded separately.
        """
        prop, sep, op = key.rpartition("@")
        if not sep or not prop or op not in OPS:
            return Invalid(f"unknown query key {key!r}")
        if op != "in":
            return cls(prop, op, scalar(unquote(raw)))
        values = tuple(scalar(unquote(x)) for x in raw.split(","))
        if "" in values:
            return Invalid(f"empty item in list {raw!r}")
        return cls(prop, op, values)

    def order(self) -> tuple[str, str, str]:
        """Return a total sort key; values of mixed types do not compare."""
        return self.prop, self.op, json.dumps(self.value)

    def json(self) -> Scalar | list[Scalar]:
        """Return the value as JSON: a list for ``in``."""
        return list(self.value) if isinstance(self.value, tuple) else self.value

    def text(self) -> str:
        """Render as CQL2 text; ``null`` with ``eq`` or ``ne`` becomes a null test."""
        prop = '"' + self.prop.replace('"', '""') + '"'
        if isinstance(self.value, tuple):
            return f"{prop} IN ({', '.join(map(_literal, self.value))})"
        if self.value is None and self.op in {"eq", "ne"}:
            return f"{prop} IS {'NOT ' if self.op == 'ne' else ''}NULL"
        return f"{prop} {_SYMBOLS[self.op]} {_literal(self.value)}"

    def tree(self) -> dict[str, object]:
        """Render as CQL2 JSON."""
        prop = {"property": self.prop}
        if isinstance(self.value, tuple):
            return {"op": "in", "args": [prop, self.json()]}
        if self.value is None and self.op in {"eq", "ne"}:
            test: dict[str, object] = {"op": "isNull", "args": [prop]}
            return test if self.op == "eq" else {"op": "not", "args": [test]}
        return {"op": _SYMBOLS[self.op], "args": [prop, self.value]}


def _literal(value: Scalar) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    return json.dumps(value)

"""The sizes in an object listing reply (§8.3).

The reply is untrusted XML: it is parsed without a DTD or entities, and
only names with a valid size are kept.
"""

from errno import EIO
from types import MappingProxyType
from typing import Literal
from xml.parsers import expat

from stacfs.errors import StacError

type Field = Literal["name", "size"]

_RECORDS = frozenset({"Blob", "Contents"})
_NAMES: MappingProxyType[str, Field] = MappingProxyType(
    {"Name": "name", "Key": "name", "Content-Length": "size", "Size": "size"}
)


def sizes(body: bytes) -> dict[str, int]:
    """Return the object names and sizes in a List Blobs or ListObjectsV2 reply.

    Args:
        body: The reply.

    Returns:
        Name to size; entries without a valid size are left out.

    Raises:
        StacError: ``EIO`` for a reply with a DTD, or one that is not XML.
    """
    scan = _Scan()
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _refuse
    parser.StartElementHandler = scan.start
    parser.EndElementHandler = scan.end
    parser.CharacterDataHandler = scan.text
    try:
        _ = parser.Parse(body, True)
    except expat.ExpatError:
        raise StacError(EIO, "object listing: not XML") from None
    return scan.found


def _refuse(*_: object) -> None:
    raise StacError(EIO, "object listing: a DTD")


class _Scan:
    """Collects ``(name, size)`` of each ``Blob`` or ``Contents`` record.

    :ivar found: Name to size of the complete records.
    :ivar _record: The fields of the open record, or ``None`` outside one.
    :ivar _field: The field whose text is being read.
    :ivar _text: The text of ``_field`` so far.
    """

    found: dict[str, int]
    _record: dict[Field, str] | None
    _field: Field | None
    _text: list[str]

    def __init__(self) -> None:
        self.found = {}
        self._record = None
        self._field = None
        self._text = []

    def start(self, tag: str, _: object) -> None:
        """Open a record, or a field inside one."""
        if tag in _RECORDS:
            self._record = {}
        elif self._record is not None and tag in _NAMES:
            self._field = _NAMES[tag]
            self._text = []

    def text(self, data: str) -> None:
        """Add text to the open field."""
        if self._field is not None:
            self._text.append(data)

    def end(self, tag: str) -> None:
        """Close a field, or a record and keep it when its size is valid."""
        record = self._record
        if record is None:
            return
        if self._field is not None and _NAMES.get(tag) == self._field:
            record[self._field] = "".join(self._text)
            self._field = None
        elif tag in _RECORDS:
            size = record.get("size", "")
            if "name" in record and size.isascii() and size.isdigit():
                self.found[record["name"]] = int(size)
            self._record = None

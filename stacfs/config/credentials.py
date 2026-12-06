"""The ``credentials`` list of the config file (§9.2)."""

from collections.abc import Callable, Mapping
from types import MappingProxyType

from stacfs.auth.command import Command
from stacfs.auth.header import Header
from stacfs.auth.storage import Storage
from stacfs.config.entry import Entry
from stacfs.config.pc import Pc
from stacfs.invalid import Invalid
from stacfs.net.split import split

_SCHEMES = frozenset({"https", "http", "s3", "gs", "az"})
_FIELDS = frozenset({"match", "auth", "allow_insecure"})
_BUILD: Mapping[
    tuple[object, tuple[str, ...]], Callable[[Mapping[str, str]], Header | Storage | Pc]
] = MappingProxyType(
    {
        ("header", ("header", "value")): lambda t: Header(t["header"], t["value"]),
        ("planetary_computer", ()): lambda _: Pc(),
        ("planetary_computer", ("subscription_key",)): lambda t: Pc(
            t["subscription_key"]
        ),
        ("aws_profile", ("profile",)): lambda t: Storage({"profile": t["profile"]}),
    }
)


def credentials(value: object) -> tuple[Entry, ...] | Invalid:
    """Return the entries of a ``credentials`` list.

    Each entry has ``match``, ``auth`` with a ``type``, and an optional
    boolean ``allow_insecure``. Auth types: ``header`` (``header``,
    ``value``), ``planetary_computer`` (optional ``subscription_key``),
    ``aws_profile`` (``profile``), ``storage`` (``options``, the fsspec
    ``storage_options``), and ``command`` (``command``, an argv list, and
    the optional ``header``, ``scheme``, ``ttl``, and ``timeout``).
    Refusals name the entry, never a value.

    Args:
        value: The parsed list.

    Returns:
        The entries, or why one is refused.
    """
    if not isinstance(value, list):
        return Invalid("config: credentials must be a list")
    found: list[Entry] = []
    for index, item in enumerate(value):
        entry = _entry(item, f"credentials[{index}]")
        if isinstance(entry, Invalid):
            return entry
        found.append(entry)
    return tuple(found)


def _entry(item: object, where: str) -> Entry | Invalid:
    if not isinstance(item, dict) or not set(item) <= _FIELDS:
        return Invalid(
            f"config: {where} must be a mapping of {', '.join(sorted(_FIELDS))}"
        )
    prefix = item.get("match")
    insecure = item.get("allow_insecure", False)
    auth = _auth(item.get("auth"))
    parts = split(prefix) if isinstance(prefix, str) else None
    if parts is None or parts.scheme not in _SCHEMES or not parts.netloc:
        return Invalid(f"config: {where}.match must be a URL prefix")
    if not isinstance(insecure, bool):
        return Invalid(f"config: {where}.allow_insecure must be true or false")
    if auth is None:
        return Invalid(f"config: {where}.auth has an unknown type or wrong fields")
    return Entry(parts.geturl(), auth, insecure)


def _auth(spec: object) -> Header | Storage | Pc | Command | None:
    if not isinstance(spec, dict):
        return None
    kind = spec.get("type")
    rest = {str(key): item for key, item in spec.items() if key != "type"}
    if kind == "command":
        return Command.parse(rest)
    if kind == "storage":
        options = rest.get("options")
        if set(rest) != {"options"} or not isinstance(options, dict):
            return None
        return Storage({str(key): item for key, item in options.items()})
    text = {key: item for key, item in rest.items() if isinstance(item, str)}
    build = _BUILD.get((kind, tuple(sorted(text))))
    return build(text) if build and len(text) == len(rest) else None

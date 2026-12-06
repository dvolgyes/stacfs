"""An operator command that prints a token, as configured (§9.2)."""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Self

_TOKEN = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
_SCHEME = re.compile(rf"(?:{_TOKEN.pattern})?")
_FIELDS = frozenset({"command", "header", "scheme", "ttl", "timeout"})


@dataclass(frozen=True)
class Command:
    """A command whose output is the token of a credential.

    :ivar argv: The program and its arguments; run without a shell.
    :ivar header: The request header that carries the token.
    :ivar scheme: The word before the token in the header; empty sends the
        token alone.
    :ivar ttl: Seconds a token stays valid when the output states no
        lifetime; ``None`` keeps it until a server refuses it.
    :ivar timeout: Seconds before the command is stopped.
    """

    argv: tuple[str, ...] = field(repr=False)
    header: str = "Authorization"
    scheme: str = "Bearer"
    ttl: float | None = None
    timeout: float = 30.0

    @classmethod
    def parse(cls, spec: Mapping[str, object]) -> Self | None:
        """Return the command of an ``auth`` mapping without its ``type``.

        Args:
            spec: ``command`` (a list of strings) and the optional
                ``header``, ``scheme``, ``ttl``, and ``timeout``.

        Returns:
            The command, or ``None`` when a field is missing, unknown, or
            of the wrong form.
        """
        argv = _argv(spec.get("command"))
        header = spec.get("header", cls.header)
        scheme = spec.get("scheme", cls.scheme)
        ttl = spec.get("ttl")
        life = None if ttl is None else _seconds(ttl)
        timeout = _seconds(spec.get("timeout", cls.timeout))
        if not (
            set(spec) <= _FIELDS
            and argv
            and isinstance(header, str)
            and _TOKEN.fullmatch(header)
            and isinstance(scheme, str)
            and _SCHEME.fullmatch(scheme)
            and timeout
            and (ttl is None or life)
        ):
            return None
        return cls(argv, header, scheme, life, timeout)


def _argv(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    args = tuple(a for a in value if isinstance(a, str) and "\0" not in a)
    return args if len(args) == len(value) and args[:1] not in {(), ("",)} else ()


def _seconds(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None

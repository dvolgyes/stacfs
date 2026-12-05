"""Replacement of the characters that untrusted names use to forge output."""

from types import MappingProxyType

_UNSAFE = MappingProxyType(
    dict.fromkeys(
        [
            *range(32),
            *range(0x7F, 0xA0),
            *range(0x202A, 0x202F),
            *range(0x2066, 0x206A),
        ],
        "?",
    )
)


def clean(text: str) -> str:
    """Replace control and bidirectional characters with ``?``."""
    return text.translate(_UNSAFE)

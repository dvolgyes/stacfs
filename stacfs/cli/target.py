"""The target of a provider for display (§3, §8.6)."""

from pathlib import Path

from stacfs.net.redact import redact
from stacfs.providers.spec import Spec


def target(spec: Spec) -> str:
    """Return the target of ``spec`` for display: a local path, or the redacted URL."""
    return str(spec.target) if isinstance(spec.target, Path) else redact(spec.target)

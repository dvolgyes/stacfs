"""The root of a mapped provider: a URL or a local file (§3.1)."""

from pathlib import Path
from urllib.parse import unquote

from stacfs.invalid import Invalid
from stacfs.net.split import split

_REMOTE = frozenset({"http", "https", "s3", "gs", "az"})


def target(text: str, cwd: Path) -> str | Path | Invalid:
    """Return the root URL, or the absolute path of a local root document.

    Args:
        text: An ``http``, ``https``, ``s3``, ``gs``, or ``az`` URL, a
            ``file`` URL, or a path, relative to ``cwd`` or absolute.
        cwd: The working directory at mount.

    Returns:
        The URL, the path, or why ``text`` is refused.
    """
    parts = split(text)
    if parts is None:
        return Invalid("not a valid URL or path")
    if parts.scheme in _REMOTE:
        return text if parts.netloc else Invalid(f"{parts.scheme} URL without a host")
    if parts.scheme == "file":
        if parts.netloc not in {"", "localhost"}:
            return Invalid("a file URL must name a local file")
        return Path(unquote(parts.path))
    if parts.scheme and len(parts.scheme) > 1:
        return Invalid(f"unsupported scheme {parts.scheme}")
    return cwd / Path(text).expanduser()

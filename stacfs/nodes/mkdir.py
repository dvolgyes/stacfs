"""``mkdir`` of a written-form query directory (§6.2, §6.3)."""

from errno import EEXIST, ENOSPC, EROFS
from pathlib import PurePosixPath

from stacfs.errors import StacError
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.resolve import resolve
from stacfs.paths.parse import parse
from stacfs.query.segment import Segment


def mkdir(mount: Mount, path: str) -> None:
    """Register the written-form query directory ``path``.

    A path-form query directory exists without ``mkdir``; the kernel answers
    ``mkdir`` of one with ``EEXIST`` before this runs.

    Args:
        mount: The mount state.
        path: An absolute path inside the mount.

    Raises:
        StacError: ``EROFS`` for a name that is no query segment and in a
            directory that cannot hold query directories; ``EEXIST`` for a
            directory that exists; ``ENOSPC`` above ``max_query_dirs``; the
            lookup error of a path-form directory that cannot exist.
    """
    raw = PurePosixPath(path).parts[1:]
    if not raw or not Segment.match(raw[-1]):
        raise StacError(EROFS, "")
    providers = frozenset(mount.sources)
    location = parse(path, providers)
    if location.last.query is not None:
        resolve(mount, location)
        raise StacError(EEXIST, "")
    container = resolve(mount, parse("/" + "/".join(raw[:-1]), providers))
    if not (isinstance(container, Folder) and container.writable):
        raise StacError(EROFS, "")
    match mount.queries.add(raw):
        case "exists":
            raise StacError(EEXIST, "")
        case "full":
            most = mount.results.search.dirs
            raise StacError(ENOSPC, f"max_query_dirs ({most}) directories exist")
        case "added":
            return

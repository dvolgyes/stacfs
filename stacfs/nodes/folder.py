"""A directory node."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from stacfs.nodes.blob import Blob
from stacfs.nodes.link import Link
from stacfs.nodes.payload import Payload
from stacfs.nodes.zipped import Zipped

type Child = Folder | Blob | Payload | Link | Zipped


@dataclass(frozen=True)
class Folder:
    """A directory whose entries are listed on demand.

    :ivar names: Lists the entry names, in listing order.
    :ivar writable: Whether query directories can be made in it (§10).
    :ivar known: The entries whose nodes are known without a request, by
        name; each is the node that a lookup of its path gives. The listing
        sends their attributes with the names (§11). Every subdirectory,
        except a written query directory, must be here: the listing sends
        the other entries as regular files.
    """

    names: Callable[[], Iterable[str]]
    writable: bool = False
    known: Callable[[], Mapping[str, Child]] = dict

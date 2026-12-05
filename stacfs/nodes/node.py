"""The type of every node."""

from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.link import Link
from stacfs.nodes.payload import Payload

type Node = Folder | Blob | Payload | Link

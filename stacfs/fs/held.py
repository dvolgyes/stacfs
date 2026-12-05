"""The state of an open zip member (§8.7, D34)."""

from dataclasses import dataclass

from stacfs.nodes.zipped import Zipped
from stacfs.zips.hold import Hold


@dataclass(frozen=True)
class Held:
    """An open zip member and the hold that pins it in the zip cache.

    :ivar zipped: The member node.
    :ivar number: Its inode number.
    :ivar hold: The zip cache state of the handle.
    """

    zipped: Zipped
    number: int
    hold: Hold

    def node(self) -> tuple[Zipped, int]:
        """Return the node and inode number, as ``getattr`` needs them.

        Returns:
            The node and its inode number.
        """
        return self.zipped, self.number

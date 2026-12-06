"""The mount as a device: the kernel features it asks for and its ``statfs`` (§10, §15)."""

from stacfs._vendor.mfusepy import FuseCapability, fuse_config, fuse_conn_info
from stacfs.data.blocks import BLOCK


class Device:
    """The callbacks that describe the whole mount to the kernel.

    The mount asks for ``PARALLEL_DIROPS``: without it, the kernel sends one
    lookup at a time for each directory, so parallel ``stat`` calls of the
    entries of one item or collection wait for each other. A kernel without
    the feature keeps that order; the mount works the same.
    """

    def init_with_config(
        self, conn: fuse_conn_info | None, config: fuse_config | None
    ) -> None:
        """Request ``PARALLEL_DIROPS`` when the mount starts.

        Args:
            conn: The connection settings that libfuse offers; ``None`` asks for nothing.
            config: Unused; the mount sets its options at launch.
        """
        del config
        if conn is not None:
            _ = conn.enable_capability(FuseCapability.PARALLEL_DIROPS)

    def statfs(self, path: str) -> dict[str, int]:
        """Describe a synthetic read-mostly device; reads are best in blocks.

        Args:
            path: Unused.

        Returns:
            The ``statvfs`` fields.
        """
        del path
        return {"f_bsize": BLOCK, "f_frsize": 4096, "f_namemax": 255}

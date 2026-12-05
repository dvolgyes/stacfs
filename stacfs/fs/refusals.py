"""The mutations that the mount refuses (§10)."""

from errno import EROFS
from typing import NoReturn

from stacfs._vendor.mfusepy import FuseOSError


class Refusals:
    """Refuses the mutations outside the query surface with ``EROFS`` (§10)."""

    def chmod(self, *_: object) -> NoReturn:
        """Refuse ``chmod``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def chown(self, *_: object) -> NoReturn:
        """Refuse ``chown``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def rename(self, *_: object) -> NoReturn:
        """Refuse ``rename``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def link(self, *_: object) -> NoReturn:
        """Refuse ``link``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def symlink(self, *_: object) -> NoReturn:
        """Refuse ``symlink``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def mknod(self, *_: object) -> NoReturn:
        """Refuse ``mknod``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def setxattr(self, *_: object) -> NoReturn:
        """Refuse ``setxattr``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def removexattr(self, *_: object) -> NoReturn:
        """Refuse ``removexattr``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

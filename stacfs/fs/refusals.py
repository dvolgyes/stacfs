"""The mutations that the mount refuses (§10)."""

from errno import EROFS
from typing import NoReturn

from mfusepy import FuseOSError


class _Frozen:
    """Refuses the mutations that stay refused on the whole mount."""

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


class Refusals(_Frozen):
    """Refuses every mutation with ``EROFS``.

    Phase 3 overrides the query-surface mutations below (§6.2, §6.3).
    """

    def mkdir(self, *_: object) -> NoReturn:
        """Refuse ``mkdir``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def rmdir(self, *_: object) -> NoReturn:
        """Refuse ``rmdir``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def create(self, *_: object) -> NoReturn:
        """Refuse ``create``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def truncate(self, *_: object) -> NoReturn:
        """Refuse ``truncate``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def write(self, *_: object) -> NoReturn:
        """Refuse ``write``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def unlink(self, *_: object) -> NoReturn:
        """Refuse ``unlink``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

    def utimens(self, *_: object) -> NoReturn:
        """Refuse ``utimens``.

        Raises:
            FuseOSError: Always ``EROFS``.
        """
        raise FuseOSError(EROFS)

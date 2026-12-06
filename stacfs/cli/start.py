"""The first run of the credential commands, before the mount starts (§9.2)."""

from stacfs.auth.credential import Credential
from stacfs.auth.helper import Helper
from stacfs.errors import StacError
from stacfs.invalid import Invalid


def start(found: tuple[Credential, ...]) -> tuple[Credential, ...] | Invalid:
    """Run each credential command once, in list order.

    A command that asks the operator for input does so now, while the
    operator is present.

    Args:
        found: The credentials of the mount.

    Returns:
        ``found``, or why the first command without a token failed.
    """
    for item in found:
        if isinstance(item.auth, Helper):
            try:
                _ = item.auth.sign(item.match)
            except StacError as error:
                return Invalid(error.message)
    return found

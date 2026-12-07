"""The credentials of a mount: the config list and the built-in provider rules (§9.2)."""

from stacfs.auth.cdse import Cdse
from stacfs.auth.command import Command
from stacfs.auth.credential import Credential
from stacfs.auth.helper import Helper
from stacfs.auth.renewal import Run
from stacfs.auth.sas import Sas
from stacfs.auth.scheme import Auth
from stacfs.auth.storage import Storage
from stacfs.config.entry import Entry
from stacfs.config.pc import Pc
from stacfs.net.sender import Sender
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec

BLOBS = "https://*.blob.core.windows.net/"
DOWNLOAD = "https://download.dataspace.copernicus.eu/"


def credentials(
    entries: tuple[Entry, ...],
    specs: tuple[Spec, ...],
    sender: Sender,
    cdse: Cdse,
    *,
    margin: float,
    run: Run | None = None,
) -> tuple[Credential, ...]:
    """Return the config credentials, then the rules of the enabled built-in providers.

    The Planetary Computer gets anonymous SAS tokens on Azure blob storage
    (D21) and the Copernicus Data Space its login on the download host (D30).
    A config entry with the same prefix replaces the built-in rule. No
    credential command runs here.

    Args:
        entries: The ``credentials`` list of the config.
        specs: The enabled providers.
        sender: Sends token requests, with retries.
        cdse: The Copernicus Data Space login.
        margin: Seconds before expiry when a token is replaced.
        run: Replaces tokens in the background; ``None`` replaces them in the request.

    Returns:
        The credentials list of the fetcher.
    """
    found = [
        Credential(entry.match, _signer(entry, sender, margin, run), entry.insecure)
        for entry in entries
    ]
    taken = {entry.match for entry in entries}
    if BUILTINS["mpc"] in specs and BLOBS not in taken:
        found.append(Credential(BLOBS, Sas(sender, margin=margin, run=run)))
    if BUILTINS["cdse"] in specs and DOWNLOAD not in taken:
        found.append(Credential(DOWNLOAD, cdse))
    return tuple(found)


def _signer(
    entry: Entry, sender: Sender, margin: float, run: Run | None
) -> Auth | Storage:
    if isinstance(entry.auth, Pc):
        return Sas(sender, key=entry.auth.key, margin=margin, run=run)
    if isinstance(entry.auth, Command):
        return Helper(entry.auth, entry.match, margin=margin, run=run)
    return entry.auth

"""The credentials of a mount: the config list and the built-in provider rules (§9.2)."""

import httpx2

from stacfs.auth.cdse import Cdse
from stacfs.auth.credential import Credential
from stacfs.auth.sas import Sas
from stacfs.config.entry import Entry
from stacfs.config.pc import Pc
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec

BLOBS = "https://*.blob.core.windows.net/"
DOWNLOAD = "https://download.dataspace.copernicus.eu/"


def credentials(
    entries: tuple[Entry, ...],
    specs: tuple[Spec, ...],
    client: httpx2.Client,
    cdse: Cdse,
    *,
    margin: float,
) -> tuple[Credential, ...]:
    """Return the config credentials, then the rules of the enabled built-in providers.

    The Planetary Computer gets anonymous SAS tokens on Azure blob storage
    (D21) and the Copernicus Data Space its login on the download host (D30).
    A config entry with the same prefix replaces the built-in rule.

    Args:
        entries: The ``credentials`` list of the config.
        specs: The enabled providers.
        client: HTTP client for token requests.
        cdse: The Copernicus Data Space login.
        margin: Seconds before expiry when a token is replaced.

    Returns:
        The credentials list of the fetcher.
    """
    found = [
        Credential(
            entry.match,
            Sas(client, key=entry.auth.key, margin=margin)
            if isinstance(entry.auth, Pc)
            else entry.auth,
            entry.insecure,
        )
        for entry in entries
    ]
    taken = {entry.match for entry in entries}
    if BUILTINS["mpc"] in specs and BLOBS not in taken:
        found.append(Credential(BLOBS, Sas(client, margin=margin)))
    if BUILTINS["cdse"] in specs and DOWNLOAD not in taken:
        found.append(Credential(DOWNLOAD, cdse))
    return tuple(found)

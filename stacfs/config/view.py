"""The config as ``/.stac/config.json`` shows it, without secrets (§9.5)."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from stacfs.auth.header import Header
from stacfs.auth.storage import Storage
from stacfs.config.model import Config


def view(config: Config) -> dict[str, object]:
    """Return every setting, with credentials reduced to prefix and type.

    URLs lose their user info, and each query parameter keeps only its
    name.

    Args:
        config: The parsed configuration.

    Returns:
        A JSON-ready mapping.
    """
    net = dict(vars(config.net)) | {"hosts": dict(config.net.hosts)}
    limits = {name: dict(vars(group)) for name, group in vars(config.limits).items()}
    entries = [
        {
            "match": _redacted(entry.match),
            "type": _kind(entry.auth),
            "allow_insecure": entry.insecure,
        }
        for entry in config.credentials
    ]
    providers = [
        {"name": item.name, "target": _redacted(item.target)}
        for item in config.providers
    ]
    return {
        "net": net,
        "limits": limits,
        "credentials": entries,
        "providers": providers,
        "allow_private_hosts": sorted(config.private),
    }


def _kind(auth: object) -> str:
    if isinstance(auth, Header):
        return "header"
    if isinstance(auth, Storage):
        return "storage"
    return "planetary_computer"


def _redacted(url: str) -> str:
    parts = urlsplit(url)
    query = urlencode(
        [(key, "") for key, _ in parse_qsl(parts.query, keep_blank_values=True)]
    )
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, host, parts.path, query, ""))

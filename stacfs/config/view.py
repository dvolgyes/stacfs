"""The config as ``/.stac/config.json`` shows it, without secrets (§9.5)."""

from stacfs.auth.command import Command
from stacfs.auth.header import Header
from stacfs.auth.storage import Storage
from stacfs.config.model import Config
from stacfs.net.redact import redact


def view(config: Config) -> dict[str, object]:
    """Return every setting, with credentials reduced to prefix and type.

    URLs are redacted as hrefs are (§8.6).

    Args:
        config: The parsed configuration.

    Returns:
        A JSON-ready mapping.
    """
    net = dict(vars(config.net)) | {"hosts": dict(config.net.hosts)}
    limits = {name: dict(vars(group)) for name, group in vars(config.limits).items()}
    entries = [
        {
            "match": redact(entry.match),
            "type": _kind(entry.auth),
            "allow_insecure": entry.insecure,
        }
        for entry in config.credentials
    ]
    providers = [
        {"name": item.name, "target": redact(item.target)} for item in config.providers
    ]
    return {
        "net": net,
        "limits": limits,
        "credentials": entries,
        "providers": providers,
        "allow_private_hosts": sorted(config.private),
        "asset_names": [
            {
                "provider": rule.provider,
                "collection": rule.collection,
                "key": rule.key.pattern,
                "name": rule.name,
            }
            for rule in config.names
        ],
        "asset_bands": [
            {
                "provider": fill.provider,
                "collection": fill.collection,
                "key": fill.key.pattern,
                "bands": [
                    {"data_type": t} | ({} if n is None else {"nodata": n})
                    for t, n in fill.bands
                ],
            }
            for fill in config.bands
        ],
    }


def _kind(auth: object) -> str:
    if isinstance(auth, Header):
        return "header"
    if isinstance(auth, Storage):
        return "storage"
    if isinstance(auth, Command):
        return "command"
    return "planetary_computer"

"""The layouts of collection, item, and asset directories (§3, §4.2, §7)."""

from types import MappingProxyType

from stacfs.project.level import Level

LEVELS = MappingProxyType(
    {
        "collection": Level(
            "collection.json",
            frozenset(
                {
                    "collection.json",
                    "summaries",
                    "assets",
                    "queryables.json",
                    "@next",
                    "@page",
                }
            ),
            frozenset({"summaries", "assets"}),
        ),
        "item": Level(
            "item.json",
            frozenset({"item.json", "properties", "assets", "vrt"}),
            frozenset({"properties", "assets"}),
        ),
        "asset": Level(
            "asset.json", frozenset({"asset.json", "size", "access"}), frozenset()
        ),
    }
)

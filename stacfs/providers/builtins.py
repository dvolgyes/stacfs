"""The built-in providers, each enabled unless its ``--no-provider-…`` flag is given (§3.1)."""

import re
from types import MappingProxyType

from stacfs.assets.rule import Rule
from stacfs.providers.spec import Spec
from stacfs.vrt.fill import Fill

S2 = "sentinel-2-l2a"

BUILTINS = MappingProxyType(
    {
        "mpc": Spec(
            "ms_planetary_computer",
            "https://planetarycomputer.microsoft.com/api/stac/v1",
            api=True,
            bands=(
                Fill(
                    re.compile(r"B0[1-9]|B1[0-2]|B8A|AOT|WVP"),
                    (("uint16", 0),),
                    collection=S2,
                ),
                Fill(re.compile("SCL"), (("uint8", 0),), collection=S2),
                Fill(re.compile("visual"), (("uint8", 0),) * 3, collection=S2),
                Fill(re.compile("image"), (("uint8", None),), collection="naip"),
                Fill(
                    re.compile("data"),
                    (("float32", None),),
                    collection="cop-dem-glo-[39]0",
                ),
            ),
        ),
        "earth-search": Spec(
            "earth_search", "https://earth-search.aws.element84.com/v1", api=True
        ),
        "cdse": Spec(
            "copernicus_dataspace", "https://stac.dataspace.copernicus.eu/v1", api=True
        ),
        "maap": Spec("nasa_maap", "https://stac.maap-project.org", api=True),
        "nbs": Spec(
            "met_nbs",
            "https://nbs.csw.met.no/stac",
            api=True,
            titles=True,
            rules=(
                Rule(re.compile(r"WWW:DOWNLOAD-1\.0-http--download"), "product.{ext}"),
            ),
        ),
    }
)

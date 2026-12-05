"""The built-in providers, each enabled unless its ``--no-provider-…`` flag is given (§3.1)."""

from types import MappingProxyType

from stacfs.providers.spec import Spec

BUILTINS = MappingProxyType(
    {
        "mpc": Spec(
            "ms_planetary_computer",
            "https://planetarycomputer.microsoft.com/api/stac/v1",
            api=True,
        ),
        "earth-search": Spec(
            "earth_search", "https://earth-search.aws.element84.com/v1", api=True
        ),
        "cdse": Spec(
            "copernicus_dataspace", "https://stac.dataspace.copernicus.eu/v1", api=True
        ),
        "maap": Spec("nasa_maap", "https://stac.maap-project.org", api=True),
        "nbs": Spec("met_nbs", "https://nbs.csw.met.no/stac", api=True, titles=True),
    }
)

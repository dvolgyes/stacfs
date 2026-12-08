# stacfs

Mount STAC catalogs and APIs as a read-only FUSE filesystem.

stacfs shows [STAC](https://stacspec.org) catalogs (SpatioTemporal Asset Catalogs) as a directory tree.
You find satellite imagery with `ls` and `cat`, search it through query directories, and read pixel windows from the mounted files with GDAL or rasterio.

## Why

A STAC search returns hundreds of kilobytes of JSON and links to gigabytes of raster data.
An AI agent, or a person in a shell, usually needs much less: one cloud-free scene over a city in one month, three bands, a small window.
In a filesystem, the agent reads small text files to select the data and reads only the pixel bytes it needs.
The JSON and the gigabytes stay on the server.
The agent never handles credentials or signed URLs; stacfs adds them to its own requests only.

## Requirements

- Linux with FUSE: `/dev/fuse` and libfuse 3 (`fusermount3`); libfuse 2 also works.
  Containers and sandboxes without FUSE access cannot use stacfs.
- libfuse 3.17.1 or newer sends file attributes with directory listings (`READDIRPLUS`); older releases work without this speedup.
- Python 3.12 or newer.

## Install

From a checkout:

```sh
uv sync
uv run stacfs --help
```

## Quick start

```sh
mkdir -p ~/stac
uv run stacfs ~/stac                # detaches; -f stays in the foreground
```

In another shell:

```sh
ls ~/stac
cat ~/stac/llms.txt
cd ~/stac/earth_search/sentinel-2-l2a
ls | head
cat '?q=bbox=13.2,52.4,13.6,52.6&datetime=2024-06-01..2024-08-31&eo:cloud_cover@lt=20&limit=5/results.tsv'
ls {id}/
gdalinfo {id}/{asset}.tif
cd; fusermount3 -u ~/stac
```

Always quote query paths: an unquoted `?` or `&` changes the meaning of the command in the shell.

## Layout

```
/llms.txt                         how the mount works, then the providers, limits, and rules of this mount
/.stac/providers.json             providers and their status
/.stac/log.jsonl                 every error, the last 1,000,000, as JSON lines
/{provider}/catalog.json
/{provider}/status.jsonl                     the last 500 errors of the provider, as JSON lines
/{provider}/{coll}/collection.json
/{provider}/{coll}/{id}/item.json
/{provider}/{coll}/{id}/properties/{key}
/{provider}/{coll}/{id}/{name}.{ext}         asset data, for example B04.tif
/{provider}/{coll}/{id}/assets/{key}/        asset.json, href, type, size, access, data.{ext}
/{provider}/{coll}/{id}/vrt/true_color.vrt
/{provider}/{coll}/@page/0002/               the second page of items; @next links to it
.../?q=EXPR/                                 a query below the root, a provider, or a collection
```

A query directory holds the matching items and the files `filter.json`, `status.json`, `count.txt`, `context.json`, `results.tsv`, and `results.geojson`.
You can also write a STAC item-search body to `filter.json` in a directory that you create with `mkdir '?q=NAME'`.
`/llms.txt` in the mount gives the full syntax.

## Providers

These providers are built in and shown by default; `--no-provider-{flag}` hides one.

| Directory | Flag | Data access |
| -- | -- | -- |
| `ms_planetary_computer` | `mpc` | Anonymous; stacfs gets the SAS tokens |
| `earth_search` | `earth-search` | Anonymous; `naip` and `landsat-c2-l2` are requester-pays |
| `copernicus_dataspace` | `cdse` | Catalog and search anonymous; data needs a free CDSE account |
| `nasa_maap` | `maap` | Anonymous |
| `met_nbs` | `nbs` | Anonymous |

Add more with `--map NAME=TARGET`.
`TARGET` is a STAC API landing page, or a static Catalog or Collection document: an `https`, `s3`, `gs`, or `az` URL, or a local file.
An `http` URL is allowed only for a host on this machine or on a private network.
Each root host must resolve when you mount, or the mount stops with an error.
A provider follows catalog links only to hosts of the same kind or more public: a local root can link to private and public hosts, a private root to private and public hosts, a public root only to public `https` hosts.

For Copernicus Data Space data, give the account with `--cdse-user` and `--cdse-pass`, or set `CDSE_USERNAME` and `CDSE_PASSWORD` in the environment, `.env.local`, or `.env` of the working directory.

## Configuration

`--config FILE` reads a YAML file.
It can add providers, credentials per URL prefix, asset name rules, band tables, and limits:

```yaml
providers:
  - name: internal
    target: https://stac.internal.example.com/
credentials:
  - match: https://stac.internal.example.com/
    auth: {type: header, header: X-API-Key, value: '${INTERNAL_STAC_KEY}'}
default_limit: 100
result_ttl_seconds: 300
tsv_columns: [eo:cloud_cover, platform, gsd, proj:code]
```

`${NAME}` takes its value from the environment, then from `.env.local`, then from `.env` of the working directory.
With `--no-dot-env`, stacfs reads neither file; use it when you mount from a directory that is not yours.
A credential goes only to URLs under its `match` prefix, never to another origin, and never over plain `http`.
`type: command` runs a command from the config (an argument list, without a shell) that prints a token, for example `[/usr/bin/gcloud, auth, print-access-token]`; [DESIGN.md §9.2](DESIGN.md#92-credentials-d7) gives the output format and the renewal rules.
`/.stac/config.json` shows the settings in effect, without secrets.
`asset_bands` gives the band data types of assets whose catalog has none, so that their VRTs can be built; [DESIGN.md §8.5](DESIGN.md#85-vrt-files-d2-option-2) describes it and the check at `open`.
The disk cache is in `$XDG_CACHE_HOME/stacfs`; `--cache-dir` changes it, and a relative path counts from the directory where you start stacfs.

## Documentation

- [DESIGN.md](DESIGN.md): the design, its decisions, the deviations of the implementation, and the verification limits.
- [docs/tla](docs/tla/README.md): a TLA+ model of the zip cache concurrency and its TLC results.

## Development

```sh
uv sync
uv run pytest tests -n auto
uv run pre-commit run --all-files
```

The tests that mount a real FUSE filesystem are skipped when `/dev/fuse` or `fusermount3` is missing.

## License

stacfs is under the BSD 3-Clause License; see [LICENSE](LICENSE).
It includes a modified copy of [mfusepy](https://github.com/mxmlnkn/mfusepy) in `stacfs/_vendor/`, under the ISC license (`stacfs/_vendor/LICENSE.mfusepy`).

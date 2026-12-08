# stacfs — Design

> **Status:** Revised design, 2026-12-05.
> Implemented in `stacfs/`; §17 lists the deviations and the verification limits.
> It supersedes the original specification, `stacfs.md`, which is not in the repository (§18).

Decision states used in this document:

- **DECIDED** — the user made the decision.
- **ADOPTED** — the decision corrects a defect found in the 2026-12-05 design review, or follows directly from a DECIDED item.
- **OPEN** — evidence or a user decision is still missing.

---

## 0. Decision log

| ID | Decision | State | Section |
| -- | -- | -- | -- |
| D1 | Queries are accepted in two forms: encoded in the path and as a written JSON filter. Both forms resolve to the same result set. D25 revises the syntax of both forms. | DECIDED | §6, [ADR-0001](docs/adr/0001-query-interface.md) |
| D2 | Asset data is read only through the mount. Generated VRT files reference mount paths. The agent never receives pre-signed URLs, `/vsicurl/` paths, or credentials. | DECIDED | §8 |
| D3 | Mount with `ro=False`. Every mutating callback returns `EROFS` except the named-query surface. | ADOPTED (required by D1) | §10 |
| D4 | One `ResultSet` abstraction for collection listings and all query scopes. Forward-only cursor pagination: a page number is never sent to a server. Numbered page directories are views of the cursor walk (D31). | ADOPTED (fixes random-access paging defect) | §5 |
| D5 | One canonical directory per item: `/{provider}/{coll}/{id}/` (D24). Query directories contain symlinks to it whose targets are computed, not written by hand. | ADOPTED (fixes broken symlink targets) | §4.3 |
| D6 | One reversible encoding for every name that comes from catalog data. | ADOPTED (fixes name collisions) | §4.2 |
| D7 | Credentials bind to URL prefixes, not to catalogs. | ADOPTED (security) | §9.2 |
| D8 | URLs taken from catalog JSON pass a scheme and host policy before any fetch. | ADOPTED (security) | §9.3 |
| D9 | Query-parameter values in every served `href` are redacted. | ADOPTED (follows D2) | §8.6 |
| D10 | STAC objects are projected into directories by one generic rule instead of hand-picked file lists. | DECIDED | §7 |
| D11 | Every result set exposes `status.json`. | ADOPTED (required by D1: `release` cannot report errors) | §5.2 |
| D12 | A mount-wide error log at `/.stac/log.jsonl` (replaced `/.stac/errors.log` on 2026-12-07), and one per provider at `/{p}/status.jsonl`. | DECIDED | §12 |
| D13 | Kernel caching through `auto_cache` and explicit timeouts; stable inodes with `use_ino=True`. | ADOPTED (fixes caching claims that did not hold) | §11 |
| D14 | fsspec is the transport, with minimal wrapping; obstore, then httpx2, only where fsspec is a bad match. | DECIDED | §9.4 |
| D15 | Unexpected exceptions map to `EIO`, not mfusepy's default `EINVAL`. | ADOPTED | §12 |
| D16 | Browse tiles (`browse/{z}/{x}/{y}.png`) are removed from scope. | DECIDED | §16 |
| D17 | Backends are synchronous. | DECIDED (original design) | §14 |
| D18 | rasterio and hypothesis are approved as test or runtime dependencies; pydantic is approved as a runtime dependency. Each needs a registry check before it is added. | DECIDED | §19 |
| D19 | pystac-client and rustac are not reused for now. Temporary deferral: the backend logic will be replaced later, and the question reopens then. | DECIDED | §14 |
| D20 | Pages are reached only through server `next` links. stacfs never sends a page number. A `next` link is followed only when its origin is the origin of the API URL. | ADOPTED (fixes the Planetary Computer paging defect: the server ignores `?page=`, so every page returned page 1) | §5.1, §14 |
| D21 | Time-limited asset tokens (Planetary Computer SAS) are a credential type. stacfs obtains them, caches them per storage container, refreshes them before expiry, and adds them to the request URL at request time only. | ADOPTED (fixes unreadable Planetary Computer assets: unsigned reads fail with HTTP 409) | §9.2, §9.4 |
| D22 | Correctness before traffic. A response becomes file bytes only when it is verifiably the requested bytes: a 206 must match its `Content-Range`, a 200 must be a body status from the requested origin or a non-HTML cross-origin redirect. Anything else is an error, never data. A server that ignores Range is read in full once, up to a size limit. | ADOPTED (fixes silent corruption: a USGS LandsatLook asset read returned the HTML of a login page as image bytes) | §8.2, §12, §19.1 |
| D23 | Providers. Built-in providers (first: `ms_planetary_computer`) are enabled by default; each has a flag pair `--provider-{flag}` / `--no-provider-{flag}`. The operator adds providers with the repeatable option `--map NAME=TARGET`. Queries work the same for every provider. | DECIDED | §3.1 |
| D24 | No fixed `collections/` or `items/` levels: the canonical path of an item is `/{provider}/{coll}/{id}/`. | DECIDED | §3, §4 |
| D25 | Query directories `?q=EXPR`, with the alias `?search=EXPR`, at any directory level above items. A query directory filters everything below it; nested query directories combine with AND. An optional `NAME:` prefix labels a query and does not change its results. Each query directory shows its filter in `filter.json`. A query directory keeps the name that the user typed. Replaces `q/…` and `search/{name}/`. | DECIDED | §6, [ADR-0002](docs/adr/0002-query-directories.md) |
| D26 | Every STAC document is normalized when loaded: each href becomes absolute. A local file can be the root of a `--map` provider, but no href can refer to a local file; such hrefs are removed. | DECIDED | §9.3 |
| D27 | Asset data files are named after the asset, `{key}.{ext}` (for example `B04.tif`), directly in the item directory. Trusted rename rules (built-in per provider, or in the config) can change the name. | DECIDED (rule format ADOPTED) | §8.1 |
| D28 | Above the item level, a filter selects collections only by `collections` and by the collection extent (`bbox`, `datetime`). Property filters, `ids`, and CQL2 apply to items only. | DECIDED (listing a provider then needs no search per collection) | §6.5 |
| D29 | Built-in providers: `ms_planetary_computer`, `earth_search`, `copernicus_dataspace`, `nasa_maap`, `met_nbs`. Besides the two the owner named, a provider is built in only when its data passes an anonymous read test. No extraterrestrial sources are built in, so `usgs_astrogeology` is removed although it passed. | DECIDED (selection, no extraterrestrial sources); ADOPTED (names and flags) | §3.1, §19.1 |
| D30 | Copernicus Data Space login: username and password from `--cdse-user` / `--cdse-pass`, the environment (`CDSE_USERNAME`, `CDSE_PASSWORD`), `.env.local`, or `.env`, in this order. stacfs gets an OpenID Connect token and reads data through the HTTPS OData alternate. Credentials and tokens are never logged. | DECIDED (sources, no logging); ADOPTED (token handling, data href) | §9.2 |
| D31 | Every directory that lists items is paged: it lists page 1, a link `@next`, and a directory `@page/` with one directory per page. Page `n` is reached by walking server `next` links (D20). `@page/` lists every page when the exact count is known and the page count is at most 9999; otherwise it lists the reached pages and one more. Page names have exactly 4 digits (`0001` to `9999`), without aliases. One lookup walks at most 100 pages. | DECIDED (paging in the namespace, `@next`, numbered pages when the count is known, 4-digit names, walk limit 100, listing limit 9999); ADOPTED (names `@page` and `@prev`, listing rule) | §5.6 |
| D32 | The Copernicus Data Space product is shown unpacked: `{id}/Product/` holds the SAFE tree from the OData `Nodes` listing, and `Product.zip` is not listed when the tree is available. | DECIDED (unpacked tree by default, zip only when the tree is missing); ADOPTED (directory name, availability by href form) | §8.7 |
| D33 | MET Norway NBS collection directories are named after the collection title (`S2A-MSI-L2A`) instead of the UUID collection ID, by a trusted rule in the built-in record. | DECIDED (title names); ADOPTED (UUID fallback, `collections=` accepts both) | §3.1 |
| D34 | MET Norway NBS zip products are shown as a directory named after the zip (`product.zip/`). The first lookup inside it reads the central directory once and caches the member attributes; entries are listed in zip order. `open` of a member starts one range stream that extracts it and then the other members in the background; a read waits until its member passes the CRC-32 check. Only extracted members are cached, for at most 3 zips, 8 GiB, and 30 minutes without use. | DECIDED (directory form, lazy open, cached attributes, zip order, stream extraction after `open` only, background extraction, serve after CRC-32, no zip kept, 3 zips, 8 GiB, 30 min, `zip_jump_bytes` 64 MiB, fsspec kept as a dependency); ADOPTED (cache on disk under `cache_dir`, one thread per zip, members through `zipfile` and `zlib` instead of fsspec `ZipFileSystem`, eviction rules) | §8.7 |
| D35 | Disk caches live under the XDG cache directory, `$XDG_CACHE_HOME/stacfs` (default `~/.cache/stacfs`), in one directory per mount that unmount removes. | DECIDED (XDG cache directory); ADOPTED (`--cache-dir`, mode `0700` and ownership checks, one directory per mount, `flock` cleanup of directories left by killed mounts) | §13 |
| D36 | The Copernicus Data Space product zips that the server assembles per request are hidden by default. `--cdse-zip` shows them; `--no-cdse-zip` hides them and is the default. Hidden means not listed and not resolvable (`ENOENT`). | DECIDED (hidden by default, flag pair); ADOPTED (which assets are on-demand zips) | §8.7 |
| D37 | mfusepy 3.2.0 is vendored in `stacfs/_vendor/` with local changes: it loads libfuse 3 when installed, else libfuse 2, and it sends complete attributes with directory entries (`READDIRPLUS`) when the operations set `use_readdir_plus` and libfuse is 3.17.1 or newer. It adds `fuse_invalidate_path`, valid only inside a callback. The hooks skip the folder. | DECIDED (vendor, hooks skip it, readdirplus); ADOPTED (libfuse 3 first) | §10, §11 |
| D38 | Assets with the `tiles` role are hidden: they describe a tile server, not data of the item. The Planetary Computer `tilejson` asset answers `HEAD` with 405 and a range read with 502. Hidden means not listed and not resolvable (`ENOENT`); `item.json` keeps them. | DECIDED | §8.1 |

---

## 1. Purpose and scope

stacfs mounts one or more STAC catalogs, called providers (§3.1), as a POSIX directory tree for AI agents.
It supports dynamic STAC APIs and static STAC catalogs, remote or in a local file.
The agent reads small text files to discover and select data, and reads pixels through the mount.
The agent never handles credentials.

**Primary use:** direct mapping.
The agent goes from provider to collection to item to asset file, for example `/ms_planetary_computer/sentinel-2-l2a/{id}/B04.tif`, and reads pixel windows with GDAL or rasterio on mount paths.
This path needs no query state.

**Secondary use:** queries.
The agent selects items by space, time, and properties through query directories (`?q=…`) at any level, or through a written `filter.json` (D1, D25).

**Non-goals:**

- Writes to catalogs (STAC Transactions).
- Derived pixel products such as previews, clipped windows, or statistics (§16).
- Any form of credential or signed URL handed to the agent (D2).

**Platform constraint:** stacfs needs FUSE (`/dev/fuse`) on Linux.
Containers and sandboxes without FUSE access cannot use it.

---

## 2. Architecture

stacfs is **a filesystem as a function of path**.
No tree is built eagerly, because catalogs contain millions of items.

1. `paths/` parses a path into a typed location.
   Parsing is pure and performs no I/O.
2. `nodes/` maps a location to a node that lists children and produces bytes lazily.
3. `fs/` implements the FUSE callbacks as resolve → node → dispatch.

Each package holds one responsibility; its `__init__.py` docstring names it and the governing sections.

```mermaid
graph TD
    cli[cli/: options, mount assembly, FUSE launch] --> fs[fs/: callbacks, stat, open handles]
    cli --> providers[providers/: built-ins, --map, names]
    cli --> config[config/: config file and limits]
    cli --> disk[disk/: cache directory of the mount]
    fs --> paths[paths/: path grammar]
    fs --> nodes[nodes/: location to node]
    fs --> search[search/: written query directories]
    paths --> query[query/: filters, canonical keys]
    nodes --> project[project/: JSON projection]
    nodes --> results[results/: result sets]
    nodes --> assets[assets/: data file names, visibility]
    nodes --> data[data/: block cache, spool, sizes]
    nodes --> vrt[vrt/: VRT documents]
    nodes --> products[products/: CDSE product trees]
    nodes --> zips[zips/: zip products]
    nodes --> names[names/: reversible names]
    results --> backends[backends/: STAC API and static]
    backends --> stac[stac/: normalization]
    backends --> net[net/: transport, URL and address policy]
    data --> net
    zips --> net
    products --> backends
    net --> auth[auth/: credentials by URL prefix]
    cache[cache/: TTL, LRU, single-flight] -.used by.-> results
    cache -.used by.-> data
```

The graph shows the main dependencies only.
The import graph of the modules has no cycles (checked 2026-12-05).
Some packages use modules of each other, for example `net/` and `auth/`.

Dependency rules:

- `fs/` imports only `FuseOSError` from mfusepy, the copy in `stacfs/_vendor/` (D37).
  Only `cli/` imports the `FUSE` class and `fuse_invalidate_path`.
  `Stacfs` in `fs/stacfs.py` is testable by direct calls without a mount.
- `net/` sends every request for a catalog-derived URL, through the URL policy and the address guard (§9).
  `auth/` sends only token requests to fixed endpoints, through the same guarded client.
  No other package opens a connection or reads a URL.
- Members of a zip go through `zipfile` and `zlib` over bytes that `net/` returned; no URL reaches `zipfile` or fsspec (§8.7).
- All state (caches, registries, clients) is created in `cli/build.py` and injected into `Stacfs`.
  No module has module-level mutable state.

---

## 3. Namespace

```
/
├── llms.txt                   how the mount works, for agents: layout, reads, VRTs, queries, paging, errors
├── .stac/
│   ├── config.json            resolved config, secrets redacted (§9.5)
│   ├── providers.json         providers, their source and kind, connection status
│   ├── log.jsonl              every error, the last 1,000,000, as JSON lines (D12)
│   └── stats.json             live counts: requests per host, bytes, connections, block cache use (§12)
├── ?q=EXPR/                   query directory over all providers (§6)
└── {provider}/                built-in or mapped provider (§3.1)
    ├── catalog.json           root object, normalized (§9.3)
    ├── status.jsonl           the last 500 errors of this provider, as JSON lines (§12)
    ├── conformance.txt        API only: one conformance class per line
    ├── queryables.json        API only, when the server offers it
    ├── ?q=EXPR/               query directory over this provider
    └── {coll}/
        ├── collection.json    full object; projection files (§7)
        ├── summaries/{key}
        ├── assets/{key}/      collection assets, same files as item assets
        ├── queryables.json    API only, when offered
        ├── ?q=EXPR/           query directory over this collection
        ├── @next              -> @page/0002, when there is a second page (§5.6)
        ├── @page/{nnnn}/      page directories 0001–9999 with symlinks to items (§5.6)
        └── {id}/              canonical item directory (§4.3); page 1 is listed here
            ├── item.json      full object; projection files (§7)
            ├── properties/{key}
            ├── {name}.{ext}   asset data, for example B04.tif (§8.1)
            ├── Product/, product.zip/   unpacked product trees, by provider rule (§8.7)
            ├── assets/{key}/
            │   ├── asset.json
            │   ├── href       redacted (§8.6)
            │   ├── type
            │   ├── roles.json
            │   ├── size       bytes, when known
            │   ├── access     range | spool, with notes (§8.2)
            │   └── data.{ext} same bytes as {name}.{ext}; always present
            └── vrt/
                ├── true_color.vrt
                └── {k1}+{k2}+....vrt   resolvable, not listed (§8.5)
```

`/llms.txt` is the static guide of the package, `stacfs/cli/llms.txt`, followed by the section "This mount", built at mount start from the configuration: each provider with its kind and redacted target, the search limits, `tsv_columns`, `cdse_zip`, and, per provider, the rename rules and band types that apply.
The section sends no request, because a listing of `/` reads the file; provider status stays in `providers.json`.
`tests/llms_test.py` checks that every fixed entry name of the fake mount appears in the guide and that every query and filter example in it parses.

`?search=EXPR` is an alias of `?q=EXPR` everywhere (D25).
A query directory contains:

```
?q=[NAME:]EXPR/
├── filter.json        the filter in effect here (§6.2, §6.3)
├── status.json  count.txt  context.json  results.tsv  results.geojson   (§5.2)
├── ?q=EXPR2/          nested query directory, AND-combined (§6.5)
└── the filtered children of the directory that contains the query directory:
      at root:        {provider}/   filtered provider views
      at provider:    {coll}/       filtered collection views
      at collection:  {id}          symlinks to canonical item directories (§4.3),
                                    page 1, with @next and @page/ (§5.6)
```

Example: Sentinel-2 items over Berlin with less than 20 % cloud cover.

```
/?q=berlin:bbox=13.2,52.4,13.6,52.6/ms_planetary_computer/sentinel-2-l2a/?q=eo:cloud_cover@lt=20/
└── S2B_MSIL2A_…  ->  ../../../../ms_planetary_computer/sentinel-2-l2a/S2B_MSIL2A_…
```

Removed relative to the previous revision (D24, D25):
`collections/`, `items/`, `q/…`, `search/{name}/`, and `query.json` (replaced by `filter.json`).
Removed relative to the original specification:
`.catalog/` (its files move to `{provider}/`), `items/page_N/` (replaced by `@page/{nnnn}/`, D31), `items/.pagination/`, `browse/` (D16), `.warning` sibling files (replaced by `access`), and `search_schema.json` (§6.4).

### 3.1 Providers (D23)

A provider is one STAC root mounted at `/{provider}/`.
Providers come from three sources:

1. **Built-in providers.**
   A built-in provider is a record compiled into stacfs: name, root URL, credential rules (§9.2), and asset rename rules (§8.1).
   Each built-in provider is enabled by default.
   `--no-provider-{flag}` removes it from the namespace, and stacfs then sends no request to it.

   | Name | Flag | Root | Credentials | Asset names |
   | -- | -- | -- | -- | -- |
   | `ms_planetary_computer` | `--provider-mpc` / `--no-provider-mpc` | `https://planetarycomputer.microsoft.com/api/stac/v1` | Anonymous SAS token per storage container (D21); subscription key optional | `{key}.{ext}` |
   | `earth_search` | `--provider-earth-search` / `--no-provider-earth-search` | `https://earth-search.aws.element84.com/v1` | None; anonymous S3 in `us-west-2`. `naip` and `landsat-c2-l2` are requester-pays and need AWS credentials. | `{key}.{ext}` |
   | `copernicus_dataspace` | `--provider-cdse` / `--no-provider-cdse` | `https://stac.dataspace.copernicus.eu/v1` | Catalog and search anonymous; data needs a CDSE account (free registration): login with `--cdse-user` / `--cdse-pass` or `CDSE_USERNAME` / `CDSE_PASSWORD` (D30, §9.2) | `{key}.{ext}` (keys are already `B04_10m`); rule: `Product` → unpacked tree `Product/` (D32, §8.7); the on-demand product zip only with `--cdse-zip` (D36) |
   | `nasa_maap` | `--provider-maap` / `--no-provider-maap` | `https://stac.maap-project.org` | None; anonymous S3 | `{key}.{ext}` |
   | `met_nbs` | `--provider-nbs` / `--no-provider-nbs` | `https://nbs.csw.met.no/stac` | None; anonymous HTTPS | Rule: key `WWW:DOWNLOAD-1.0-http--download` → `product.{ext}`; zip products as directory `product.zip/` (D34, §8.7); collection directories named by title (D33) |

   Selection (D29): the owner chose Earth Search and Copernicus Data Space, and asked for further NASA, USGS, and Norwegian providers only when their data is readable without an account.
   Each of the further providers passed an anonymous 16-byte range read on 2026-12-05 (§19.1).
   Copernicus Data Space fails that test; it is built in by the owner's choice, and its data reads need the login of D30.
   Rejected after the same test: NASA VEDA (`s3://veda-data-store` answers 403 without credentials), NASA CMR-STAC (Earthdata Login), USGS LandsatLook (login or requester-pays), ESA MAAP (`catalog.maap.eo.esa.int` answers 415 for item requests).
   USGS Astrogeology (`https://stac.astrogeology.usgs.gov/api`) passed, but the owner excluded extraterrestrial sources for now; `--map` can still mount it.
   No USGS provider is therefore built in; USGS Landsat on Earth Search (`landsat-c2-l2`) is requester-pays.

   **Collection names of `met_nbs` (D33).**
   NBS collection IDs are UUIDs (`1765043e-0a90-53e1-b0ca-931e3dee10db`); their titles are product types (`S2A-MSI-L2A`).
   The built-in record names each collection directory after the collection `title`.
   A title that is not unique among the provider's collections, or that does not match `[A-Za-z0-9][A-Za-z0-9._-]{0,127}`, is not used: that collection keeps its encoded ID as its name, and the error log names it.
   A title that equals the encoded ID of another collection is not used either, so two collections never share a name.
   Server requests use the collection ID; `collection.json` keeps it.
   `collections=` in a query accepts the directory name and the ID.
   A path lookup accepts only the directory name.
   Observed 2026-12-05: all 122 NBS titles are unique and match the pattern.
   A Planetary Computer collection that advertises `msft:requires_account` counts as account-protected only when a read with an anonymous token fails (observed 2026-12-05: `sentinel-1-rtc` advertises it, and an anonymous token reads its data).

2. **Mapped providers:** `--map NAME=TARGET`, repeatable.
   `TARGET` is one of:

   - an `https` URL of a STAC API landing page, or of a static Catalog or Collection document;
     an `http` URL only when its host is a loopback or private address (§9.3);
   - an `s3`, `gs`, or `az` URL of a static Catalog or Collection document;
   - a local file path (absolute, relative to the working directory at mount, or a `file` URL) of a static Catalog or Collection document.
     A local document cannot refer to other local files (D26, §9.3).

   The host of each root URL is resolved once at mount, and its addresses give the category of the provider (§9.3).
   A root that does not resolve, or resolves to no usable address, refuses the whole mount with an error that names the provider.
   After the mount, a root that stops resolving fails only the operation that needs it, and the reason goes to `/{p}/status.jsonl` (§12).

3. **Config providers:** entries under `providers:` in the config file, with the same `name` and `target` fields as `--map`.

Rules:

- A provider name must be unchanged by `encode` (§4.2), must not start with `.`, `?`, or `@`, and must not be `llms.txt`.
  Names are case-sensitive; built-in names are lowercase.
- Two enabled providers with the same name stop the mount with an error.
  This includes a mapped provider that has the name of an enabled built-in provider.
- The kind of a mapped provider is detected on the first access, from its root document:
  a document whose `conformsTo` lists STAC API Core selects the API backend; a Catalog or Collection selects the static backend.
  A Collection root is a provider with exactly one collection, so every provider has the same path depth.
  Any other root type fails the provider with `EIO`, with the reason in `/.stac/providers.json` and the error log.
- A static provider lists every collection reachable through child links, at any depth, as one flat list (§14).
  When two collections have the same ID, the first in breadth-first order wins; the error log names the others.
- Queries work on every provider: API providers evaluate them on the server where possible, static providers locally (§5.4).

---

## 4. Paths

### 4.1 Grammar

A segment that starts with `?q=` or `?search=` is a **query segment** (§6.2).
All other segments are **object segments**.
The object segments of a path, in order, form its **canonical path**, which must match this table:

| Canonical path | Location |
| -- | -- |
| `/` | `Root` |
| `/.stac/{file}` | `MetaFile(file)` |
| `/{p}` | `ProviderDir(p)` |
| `/{p}/{catalog.json,conformance.txt,queryables.json}` | `ProviderFile(p, file)` |
| `/{p}/{coll}` | `CollectionDir(p, coll)` |
| `/{p}/{coll}/{file}`, `/{p}/{coll}/summaries/{key}`, `/{p}/{coll}/assets/{key}/{file}` | `ObjectFile(collection, path)` / `AssetFile` |
| `/{p}/{coll}/{id}` | `ItemDir(p, coll, id)` |
| `/{p}/{coll}/{id}/...` | `ObjectFile(item, path)` / `AssetDataFile` / `AssetDir` / `AssetFile` / `VrtFile` |

In `/{p}/{coll}/{x}`, `x` is a fixed or projected entry of the collection when one has that name, and otherwise an item ID ("reserved names win", §4.2).

Query segments may appear after `/`, after `/{p}`, and after `/{p}/{coll}`, any number of times, also directly after each other.
They form the query chain of the path.

| Path | Location |
| -- | -- |
| `{container}/{qseg}` | `QueryDir(scope, chain)` |
| `{container}/{qseg}/{file}`, `file` a result-set file (§5.2) | `ResultFile(scope, chain, file)` |
| `{chain path}/{p}` or `{chain path}/{p}/{coll}` | `ViewDir(canonical, chain)`: filtered children only |
| `{chain path}/{p}/{coll}/{id}` | `ResultLink(canonical, chain)` |

`{container}` is a path that resolves to `Root`, `ProviderDir`, `CollectionDir`, `QueryDir`, or `ViewDir`.
`scope` is the canonical path of the container: root, provider, or collection.
A `ViewDir` lists only the filtered children and nested query directories; the metadata files stay in the canonical directory.

These paths resolve to `ENOENT`:

- a query segment inside `.stac` or below an item;
- a path that continues below a `ResultLink` (the kernel follows the symlink and never sends such a path);
- any canonical path outside the table.

Existence of the referenced objects is checked by the node layer, not by the parser.
The parser needs the set of provider names, which is fixed at mount; it performs no I/O.

### 4.2 Name encoding (D6)

Collection IDs, item IDs, asset keys, property keys, and summary keys come from untrusted catalog data.
One function pair, `encode(name)` and `decode(name)` in `names.py`, converts them to file names and back.

`encode` percent-encodes these characters and keeps all other characters:

- `%` (the escape character itself),
- `/` and NUL (invalid in POSIX names),
- a leading `.` (prevents `.`, `..`, and hidden names),
- a leading `?` (prevents names that look like query segments),
- a leading `@` (prevents names that look like page entries, §5.6).

Colons are valid in Linux file names, so `eo:cloud_cover` stays `eo:cloud_cover`.
The earlier `:` → `__` mapping is dropped, because it cannot be reversed.

If an encoded name exceeds 255 bytes, `encode` returns its first 200 bytes, then `~`, then 16 hex digits of a SHA-256 hash of the full name.
`names.py` records the long name when it lists it.
A lookup of a hashed name that was never listed resolves to `ENOENT`.

Provider names come from the built-in records, the config, or `--map` (§3.1).
`providers.py` rejects provider names that `encode` would change.

**Reserved names win.**
A directory can mix fixed entries, projected keys, asset data files, and child IDs.
On a name conflict, the earlier kind in this order wins:

| Directory | Precedence |
| -- | -- |
| Provider | fixed files (`catalog.json`, `conformance.txt`, `queryables.json`), then collection IDs |
| Collection | fixed entries (`collection.json`, `summaries`, `assets`, `queryables.json`, `@next`, `@page`), then projected keys, then item IDs |
| Item | fixed entries (`item.json`, `properties`, `assets`, `vrt`), then asset data files and product trees (§8.7), then projected keys |
| Query directory | `filter.json`, result-set files, `@next`, and `@page`, then nested query directories, then children |

A projected key that loses stays readable in the full JSON file.
An asset data file that loses stays readable as `assets/{key}/data.{ext}`.
An item ID that loses to a collection entry stays reachable through a query directory, which holds no metadata entries: `/{p}/{coll}/?q=ids={id}/{id}`.

### 4.3 Canonical items and symlinks (D5)

Each item has exactly one canonical directory: `/{provider}/{coll}/{id}/` (D24).

Below a query segment, every item is a symlink to its canonical directory.
The link keeps the provider and collection levels, because STAC item IDs are unique only within a collection:
a query at root scope lists `{provider}/{coll}/{id}`, at provider scope `{coll}/{id}`, at collection scope `{id}`.

The symlink target is computed as `posixpath.relpath(canonical_dir, posixpath.dirname(link_path))`.
The depth varies with the number and position of query segments, so no target is written by hand.
Examples:

| Link | Target |
| -- | -- |
| `/{p}/{coll}/?q=A/{id}` | `../{id}` |
| `/?q=A/{p}/{coll}/{id}` | `../../../{p}/{coll}/{id}` |
| `/?q=A/{p}/{coll}/?q=B/{id}` | `../../../../{p}/{coll}/{id}` |

A collection directory resolves any item ID on lookup.
Its listing shows page 1 of the collection's default result set (§5), after its metadata entries, then `@next` and `@page/`.
Later pages are in `@page/{nnnn}/` (§5.6).

By-ID resolution:

- **STAC API:** `GET /collections/{coll}/items/{id}`.
- **Static STAC:** (1) the ID index filled during traversal, (2) the best-practice layout `{collection_dir}/{id}/{id}.json`, (3) a bounded traversal (`static_scan_limit`).
  If all three fail, the lookup resolves to `ENOENT` and the reason goes to the error log.

---

## 5. Result sets (D4)

### 5.1 Model

A `ResultSet` is identified by `(scope, canonical_query)` and is immutable for its lifetime.
`canonical_query` is the canonical form of the effective filter: all query segments and written filters on the path, combined (§6.5).
It holds the pages fetched so far and the cursor to the next page.
A collection's item listing is the result set of the empty query at collection scope.

Pagination is forward-only.
STAC API pages are reached through `next` links, including links that carry a POST body.
Static catalogs are reached through item and child links.
No page number is sent to a server; the numbered page directories of §5.6 walk the `next` links.

Paging rules (D20):

- The first request has no paging parameter other than `limit`.
- Each later request is the `next` link of the previous response, exactly as given: `href` resolved against the response URL, `method`, `body`, and `merge`.
  stacfs does not build a paging URL itself.
  Servers page with opaque tokens (Planetary Computer: `token=next:…`) and silently ignore `page=`, so a constructed `page=N` URL returns the first page again.
- A `next` link whose scheme, host, or port differs from the API URL is not followed.
  The result set ends there, with state `partial` and a warning in `status.json`.
  Following it would send the catalog's credentials (§9.2) and requests to a host that catalog data chose.
- A response without a `next` link ends the result set.
- A repeated `next` URL (a cycle) ends the result set with state `partial`.
- The walk is single-flight per result set (§15): concurrent readers do not fetch a page twice and cannot attach a page to the wrong position.

Each server request asks for `page_size` items (default 100, at most 1000); one server response is one page (§5.6).
`limit=N` in a query bounds the items of the result set over all pages.
Without `limit`, the result set ends where the server's `next` links end.
The result files (`results.tsv`, `results.geojson`) hold the first `limit` items, at most `max_result_items` (default 1000); without `limit`, the first `default_limit` (100).

A result set is executed lazily, on the first read of `count.txt`, `context.json`, `results.tsv`, or `results.geojson`, or on the first listing of a collection-scope query directory or collection view.
Reading `filter.json` or `status.json` does not execute it.

A result set is a snapshot.
After `result_ttl_seconds` (default 300) without access to it or to one of its pages, the next access executes it again.
The time restarts at each access, so that a walk over many pages (§5.6) stays in one snapshot.
The `st_mtime` of its files is the execution time.

### 5.2 Files in every query directory

The result-set files appear only in query directories, not in views (§4.1).
They cover every item below the scope of the query directory: root scope covers all providers (§5.5), provider scope one provider, collection scope one collection.

| File | Content |
| -- | -- |
| `filter.json` | Path form: the canonical effective filter as a STAC item-search body, read-only. Written form: the bytes last written (§6.3). |
| `status.json` | `{"state": "pending" \| "ok" \| "partial" \| "error", "executed_at", "name", "effective": {...}, "warnings": [], "error": {...} \| null, "request": {...}}`. `name` is the query label or `null`; `effective` is the effective filter. Always readable. |
| `count.txt` | Matched count as an integer, or `unknown`. |
| `context.json` | `{"matched", "matched_kind": "exact" \| "estimate" \| "unknown", "returned", "limit", "truncated"}`; `truncated` is `true` when the server has, or may have, items that the result files omit, because of `limit`, `max_result_items`, or the merge of several providers |
| `results.tsv` | Header row, then one row per item: `rank`, `provider`, `collection`, `id`, `datetime`, then the item properties in `tsv_columns` (default `eo:cloud_cover`, `platform`, `gsd`, `proj:code`; at most 32 distinct printable names of 1 to 256 characters, the same for the whole mount). `proj:code` falls back to `EPSG:<proj:epsg>`, and `gsd` to the finest asset `gsd`. Empty cell when absent. |
| `results.geojson` | FeatureCollection of the exposed items in full, hrefs redacted (§8.6); items from slim pages are read again (§5.4). |

`results.tsv` carries the server's order.
`ls` sorts names, so it cannot show rank.

When the state is `error`, reads of `count.txt`, `context.json`, and `results.*`, and listings of the filtered children, fail with `EIO`.
`status.json` explains the error.

### 5.3 Counts

The count comes from `numberMatched` (exact) or the context extension's `matched`.
If the server provides neither, the count is `unknown`.
stacfs never sends `limit=0`: the STAC API item-search specification sets the minimum `limit` to 1.

### 5.4 Execution by capability

The query is sent to the server in the strongest form the server supports:

1. CQL2 filter (`filter` conformance class), or
2. the `query` extension, or
3. local evaluation.

**Local evaluation** applies when the server cannot evaluate a constraint, and always for static catalogs.
The local evaluator scans the items in source order up to `static_scan_limit` (default 10 000).
If the scan stops at that limit, the state is `partial` and `status.json` says how many items were scanned.

`sortby` without server sort support is an error, because sorting a bounded scan does not give the top results.

Item objects from a result set seed the item cache only if the query has no `fields` restriction.
Partial items must not answer canonical item reads.

**Slim pages.**
When the server declares the `fields` extension of item search and the query has no `fields` of its own, every result page asks only for what the page directories, `results.tsv`, and the root-scope merge use.
The page includes `id`, `collection`, `properties.datetime`, the `tsv_columns` properties, `properties.proj:epsg` for the `proj:code` fallback, and each `sortby` key as a property and as a top-level member.
It includes `assets` only when `gsd` is a column, because the `gsd` fallback reads asset `gsd`; otherwise it excludes `assets`.
It always excludes `geometry`, `bbox`, and `links`.
On the Planetary Computer a page of 100 Sentinel-2 items is 23 KB without assets and 1.3 MB with them, against 1.5 MB in full.
The items of a slim page do not fill the item cache, so an item directory opened from a query directory reads its item.
`results.geojson` reads the items of a slim provider in full: one `ids` search per collection and 100 items, then one item read for each item that the search does not return.
`filter.json` and `status.json` show the user's filter, without the added `fields`.

### 5.5 Root scope

A root-scope query runs once per enabled provider in a bounded thread pool.
With `sortby`, the per-provider results are merged by sort key (k-way merge).
A sort key is read from `properties`, else from the item; numbers come before text (booleans count as text), and items without the key come last; `desc` reverses numbers and text, and a full tie keeps provider-name order.
Without `sortby`, results are concatenated in provider-name order.
`limit` applies to the total.
A provider that fails makes the state `partial`; `status.json` lists the failure per provider.
Results from different providers are not deduplicated.
One acquisition can appear under several providers with different item IDs, for example Planetary Computer `S2B_MSIL2A_20260614T101559_R065_T33UUU_20260614T122401` and Copernicus Data Space `S2B_MSIL2A_20260614T101559_N0512_R065_T33UUU_20260614T122401` (the processing baseline `N0512` is only in the second).
`/llms.txt` says this, and recommends `collections=` or a provider-scope query when one copy is enough.

### 5.6 Page directories (D31)

Every directory that lists items is paged: the collection directory, a filtered collection view below a query segment, and a collection-scope query directory.

```
{coll}/                          or  …/?q=…/{p}/{coll}/   or  {coll}/?q=…/
├── … page 1: canonical item directories in {coll}/, symlinks elsewhere (§4.3)
├── @next -> @page/0002          when page 1 has a `next` link
└── @page/
    ├── 0001/  0002/  0003/  …   listed by the rule below
    └── {nnnn}/
        ├── {id} -> …            symlinks to canonical item directories (§4.3)
        ├── @next -> ../{n+1}    when page n has a `next` link and n < 9999, 4 digits
        └── @prev -> ../{n-1}    when n > 1, 4 digits
```

Example: `/{p}/{coll}/@page/0007/{id}` links to `../../{id}`, which the collection directory resolves by ID (§4.3).

**Pages.**

- A page is one server response, requested with `limit=page_size`.
  A server can return fewer items than requested; the page then holds fewer.
  For static providers, a page is a slice of `page_size` items in traversal order.
- `@page/0001/` holds the same items as the directory's own listing.
- Page names are exactly 4 decimal digits, from `0001` to `9999`, so `ls` sorts them in page order.
  No other spelling resolves: `@page/1`, `@page/01`, `@page/00001`, and `@page/0000` resolve to `ENOENT`; there are no aliases or links to other spellings.
- A result set has at most 9999 pages.
  When page 9999 has a `next` link, the result set ends there: page 9999 has no `@next`, the state is `partial` (§5.1), and `status.json` says that the page limit was reached and recommends a narrower query.
- A page with no items ends the result set, also when it has a `next` link.
- `limit=N` (§5.1) ends the result set after `N` items; the last page is cut there.

**Reaching a page.**

- Pages are reached only through server `next` links (D20).
  The result set keeps the `next` link of every page it reached, so a reached page costs at most one request after its items leave the cache, and `@next` from a reached page costs one request.
- A lookup of a page after the last reached page walks forward from there.
  One lookup makes at most `max_page_walk` (default 100) requests.
  Measured 2026-12-05 at 100 items per page: about 0.4 s per page on Planetary Computer and about 2 s per page on Copernicus Data Space and Earth Search, so a 100-page walk takes about 40 s to 200 s, and the walking `ls` or `cd` blocks for that time.
  The kernel sets no FUSE request timeout on the development machine (`/proc/sys/fs/fuse/default_request_timeout` and `max_request_timeout` are 0); a caller's own timeout, such as an agent tool limit, can end the command first.
  When the target is further, the lookup fails with `EIO`, the error log names the furthest reached page, and the reached pages stay.
  A repeated lookup continues from there.
  `/llms.txt` recommends `@next` or a narrower query instead of a jump.
- A lookup of a page after the last page resolves to `ENOENT`.
- **Next page ahead.**
  When a lookup of page `n` ≥ 2 makes page `n` the last reached page and page `n` has a `next` link, a background job reaches page `n+1`.
  Page 1 starts no job, because most readers stop at page 1.
  The job uses the walk lock of the result set, so a lookup of page `n+1` during the job waits for it and sends no second request.
  A failed job stays in the result set as a failure, which a later lookup retries; until then `status.json` shows the state `partial`.
  The jobs run on 2 worker threads; unmount drops the waiting jobs.

**Listing `@page/`.**

1. When the count is exact (`numberMatched`, §5.3) and the page count is at most `max_listed_pages` (default and maximum 9999, the 4-digit limit): pages `0001` to `ceil(min(count, limit) / s)`, without fetching them.
   `s` is `page_size`, or the item count of page 1 when page 1 holds fewer than `page_size` items and has a `next` link (the server caps the page size).
2. Otherwise: the reached pages, and the next page when the last reached page has a `next` link.
   An estimated or unknown count uses this rule.

Observed on 2026-12-05: Planetary Computer and Copernicus Data Space return no `numberMatched` for item lists or searches, so their pages are listed by rule 2.
Earth Search and MET Norway NBS return it; Earth Search `sentinel-2-l2a` has 52 355 481 items, which is more than `max_listed_pages` pages, so a narrower query is listed by rule 1 and the whole collection by rule 2.

**Consistency.**
The pages belong to one result-set snapshot (§5.1).
When a snapshot expires and runs again on a catalog that changed (Planetary Computer and Copernicus Data Space add items continuously), page boundaries can move: a walk that crosses the expiry can see an item twice or miss one.
The expiry restarts at each page access, so a continuous walk does not cross it.
`status.json` gives `executed_at`.

---

## 6. Queries (D1)

### 6.1 Query model

`query.py` defines one immutable `Query`:

| Field | Meaning |
| -- | -- |
| `collections` | Collection IDs (root and provider scope only). |
| `ids` | Item IDs. |
| `bbox` | 4 or 6 numbers. |
| `datetime` | Instant or interval; either end may be open. |
| `filters` | List of `(property, operator, value)`; operators `eq ne lt le gt ge in`. |
| `cql2` | CQL2 text, AND-combined with `filters`. |
| `sortby` | List of `(property, direction)`. |
| `limit` | Integer, `limit ≥ 1`. Bounds the items over all pages; the result files hold at most `max_result_items` of them (§5.1). |
| `passthrough` | Item-search fields that the path form cannot express (`intersects`, `fields`, `query`), from a written `filter.json` only. |

The canonical form has sorted keys, sorted `filters`, and normalized numbers.
The result-set key is the SHA-256 of the canonical JSON.
Two queries with the same canonical form share one result set.
The query name (§6.2) is not part of the canonical form.

### 6.2 Path form (D25)

A query segment has this syntax:

```
?q=[NAME:]EXPR          or          ?search=[NAME:]EXPR
EXPR       := CONSTRAINT ( "&" CONSTRAINT )*
NAME       := [A-Za-z0-9_-]{1,64}
```

- `?q=` and `?search=` are aliases: the same `EXPR` gives the same result set.
  The directory keeps the exact name it was opened or created with.
  stacfs does not rename it, redirect it, or link one spelling to the other.
- `NAME` is a label for readability.
  It does not change the filter.
  `status.json` shows it.
- **Name or property (DECIDED).**
  STAC property names also contain `:` (`eo:cloud_cover`), so `?q=eo:cloud_cover@lt=20` can be read as the name `eo` with the constraint `cloud_cover@lt=20`.
  Rule: the text before the first `:` is the name when it matches `NAME`.
  A query without a name whose first constraint is a prefixed property starts with `:` (`?q=:eo:cloud_cover@lt=20`) or puts another constraint first.
  `status.json` shows the parsed name and filter, so a misread is visible.
- Constraints are separated by `&` (DECIDED).
  Constraint order does not change the query.
- `?q=A&B` and the nested `?q=A/?q=B` give the same result set (§6.5).
  Nesting is the way around the 255-byte limit of one path segment.

| Constraint | Meaning | Example |
| -- | -- | -- |
| `bbox=w,s,e,n` | Bounding box | `bbox=13.2,52.4,13.6,52.6` |
| `datetime=a..b` | Interval; `a..` and `..b` are open-ended; a single value is an instant | `datetime=2024-06-01..2024-08-31` |
| `collections=a,b` | Collections (root and provider scope) | `collections=sentinel-2-l2a` |
| `ids=a,b` | Item IDs | `ids=S2A_…,S2B_…` |
| `{prop}@{op}={value}` | Property comparison | `eo:cloud_cover@lt=20` |
| `sortby=+p,-q` | Sort order | `sortby=+eo:cloud_cover` |
| `limit=N` | Result bound | `limit=10` |
| `filter={cql2-text}` | CQL2 text, percent-encoded | `filter=platform%3D%27sentinel-2a%27` |

Rules:

- Keys and values are percent-decoded.
  `/` inside a value must be written as `%2F`, and `&` as `%26`.
- A value is parsed as a JSON scalar when it is valid JSON; otherwise it is a string.
  `20` is a number, `true` is a boolean, `0042` and `sentinel-2a` are strings, `%220042%22` is the string `0042`.
- `@` separates property and operator, because `@` does not occur in STAC property names.
- Repeated `{prop}@{op}` constraints are AND-combined.
  A repeated scalar key (`bbox`, `datetime`, `limit`, `sortby`) in one segment resolves to `ENOENT`.
- An unknown key or a malformed value resolves to `ENOENT`; the reason goes to the error log.
- `filter.json` in a path-form query directory is read-only and shows the effective filter as a STAC item-search body.
  It is the bridge from the path form to the written form.

**Listing.**
A path-form query directory is resolvable without being listed.
`mkdir` of a path-form segment fails with `EEXIST`: the kernel looks the name up first, finds an existing directory, and never calls the `mkdir` callback (observed 2026-12-05).
Only written-form directories (§6.3) can therefore be registered and listed.

**Shell quoting.**
Query paths must be quoted in shells.
zsh (default option `NOMATCH`) refuses an unquoted word with `?` that matches no listed name, and the request never reaches stacfs; bash passes such a word unchanged (observed 2026-12-05).
An unquoted `&` ends the shell command.
`/llms.txt` gives quoted examples.
Python, GDAL, and rasterio take the path as given.

Example:

```bash
cd /mnt/stac/ms_planetary_computer/sentinel-2-l2a
cat '?q=summer:bbox=13.2,52.4,13.6,52.6&datetime=2024-06-01..2024-08-31&eo:cloud_cover@lt=20&sortby=+eo:cloud_cover&limit=10/results.tsv'
ls '/mnt/stac/?q=bbox=13.2,52.4,13.6,52.6/ms_planetary_computer/'
```

### 6.3 Written form

A query directory whose segment has a name and no `EXPR` (`?q=NAME` or `?search=NAME`) holds a writable `filter.json`.
It replaces `search/{name}/query.json` of the previous revision.
`stacfs/search/queries.py` keeps a registry of `path segments → committed bytes`; the result set comes from §5.
Registrations are kept in memory, at most `max_query_dirs` (default 1000) per mount.
A registered directory is listed by its parent, after the other entries, with the exact segment that `mkdir` used, until `rmdir` or unmount.

| Operation | Behavior |
| -- | -- |
| `mkdir {container}/?q=NAME` | Registers the directory. The container must accept query directories (§10), else `EROFS`; an existing name gives `EEXIST`; above `max_query_dirs`, `ENOSPC`. |
| `create`, `open` for writing | Allocates a draft on the handle: empty for `create` and `O_TRUNC`, else the committed bytes. |
| `write` | Writes into the draft at the given offset; above 1 MiB, `EFBIG`. |
| `truncate` | mfusepy passes only the path, also for `ftruncate` and for the `O_TRUNC` of `open`: cuts the committed bytes and every open draft of the file. |
| `flush` | Runs inside `close`: commits a changed draft, then returns `EINVAL` if it is not JSON. The next reader sees the commit. |
| `release` | Commits a changed draft that no `flush` saw. A draft without a `write` (`touch`) commits nothing. |
| `read filter.json` | Returns the bytes last committed. |
| `unlink filter.json` | Clears the committed bytes; the directory is pending again. Without committed bytes, `ENOENT`. |
| `rmdir {container}/?q=NAME` | Removes the registration and every registration below it. A path-form or other directory gives `EROFS`; an unregistered name, `ENOENT`. |
| `utimens filter.json` | Accepted, no effect (`touch` works). |
| Any other create, `rename`, `link`, `symlink` | `EROFS`. |

A committed body is parsed at each resolution as a STAC item-search body into a `Query`.

| State | Directory | Entries |
| -- | -- | -- |
| Pending: nothing committed | `0o555` | `status.json` (state `pending`) |
| Invalid: committed bytes that are not a valid body | `0o555` | `filter.json`, `status.json` (state `error`; `error.message` gives the reason; `provider` and `status` are `null`) |
| Ready | `0o755` | The result-set files (§5), the items, `@page`, and the committed `filter.json` (`0o644`) |

A pending or invalid directory refuses `mkdir` inside it with `EROFS`; its `filter.json` can still be created, because the mount does not use `default_permissions`.
A name-only segment without a registry entry resolves to `ENOENT`.
The effective filter of a written-form directory is the written body AND all enclosing query segments (§6.5).

Supported write commands: `cat > filter.json`, `echo '…' > filter.json`, `tee filter.json`, Python `open(…, "w")`.
Editors that save through a temporary file and `rename` are not supported; `/llms.txt` says so.

Many shells ignore errors from `close()`; Python reports the `EINVAL` (observed 2026-12-05).
`status.json` is therefore the authoritative place for validation and execution errors.

The body uses STAC item-search syntax (`bbox`, `datetime` with `/`, `intersects`, `collections`, `ids`, `filter`, `filter-lang`, `query`, `sortby`, `limit`, `fields`).
Written filters are kept in memory and are lost at unmount.

### 6.4 Validation

`query.py` validates structure locally: types, `bbox` length, `datetime` syntax, `limit` range, and operator names.
The server validates semantics.
On a server error, `status.json` contains the HTTP status and the server's error body, with secrets redacted.

`/{p}/queryables.json` and `/{p}/{coll}/queryables.json` show the server's queryables, when offered.
They are listed when the API conforms to the `filter` extension of item search, and fetched on first access, not by a listing.
A server that answers 404 has none: the file does not exist.
Hrefs in them are redacted (§8.6).
The earlier `search_schema.json` is removed: STAC APIs do not publish a JSON Schema for the search body, and the old design fetched it from the mount's own path.

### 6.5 Filter inheritance (D25, D28)

The effective filter of a path is the AND of all its query segments and written filters, from the root down.

| Key | Combination |
| -- | -- |
| `bbox` | Intersection. Disjoint boxes give an empty result (state `ok`, count 0), not an error. |
| `datetime` | Intersection of the intervals; disjoint intervals give an empty result. |
| `collections`, `ids` | Intersection of the sets. |
| `{prop}@{op}`, `filter` (CQL2), written `query` | AND. |
| `limit` | The smallest value. |
| `sortby` | At most one on the path; a second resolves to `ENOENT`. |
| `intersects`, `fields` (written form only) | At most one on the path; a second makes the state `error`. |

What a filtered directory lists:

| Level | Listed children |
| -- | -- |
| Root query directory | Every enabled provider, as a view. No request is sent. |
| Provider query directory or view | Collections that pass `collections` and whose extent intersects `bbox` and `datetime`. A collection without a valid extent is listed. Property filters, `ids`, and CQL2 do not hide collections (D28), so a listed collection can have no matching items. |
| Collection query directory or view | Items of the effective filter, at most `limit`, as symlinks (§4.3). |

The result-set files of a query directory (§5.2) apply the full effective filter to all items below its scope.

---

## 7. Object projection (D10)

One rule converts catalog, collection, item, and asset objects into directories.

1. `{type}.json` holds the full object (`catalog.json`, `collection.json`, `item.json`, `asset.json`), with hrefs redacted (§8.6).
2. Each top-level key that is not a reserved name becomes an entry:
   - a scalar becomes a file named `{key}`: strings as raw text, other scalars as JSON literals, each followed by a newline;
   - an array or object becomes a file named `{key}.json`.
3. These containers become directories, and their keys follow rule 2 one level deep:
   `properties/` (item), `summaries/` (collection), `assets/` (item and collection).
4. Each `assets/{key}/` directory also has the asset files from §8.
5. Each item directory also has one data file per asset, named by §8.1.
6. Name conflicts follow the precedence of §4.2.

Examples: `{coll}/{id}/properties/eo:cloud_cover` contains `12.4`, `{coll}/{id}/bbox.json` contains the bbox array, `{coll}/description` contains the description text.

This rule replaces the hand-picked file lists of the original specification (`datetime.txt`, `bbox.geojson`, `keywords.txt`, `href.txt`, …).
STAC extensions appear without code changes.

The size of a projected file requires its object.
`getattr` on projected files therefore fetches the object once and serves it from the cache afterwards.

---

## 8. Asset data access (D2)

### 8.1 Asset data files (D27)

Each asset has two data files with the same bytes:

- `{name}.{ext}` in the item directory, for example `B04.tif`: the name for agents and tools;
- `assets/{key}/data.{ext}`: always present, independent of rename rules and name conflicts.

An asset with the `tiles` role has neither data file, and no `assets/{key}/` directory (D38).

A data file is a byte-exact proxy of the remote object.
A FUSE `read(offset, size)` maps to a ranged read of the same bytes.
stacfs does not parse TIFF structure: GDAL issues its own reads for headers, IFDs, and tiles.

`ext` comes from the suffix of the URL path of the asset's primary `href` (query string ignored).
If there is no suffix, `ext` comes from the asset's `type` through the MIME map in `constants.py`, else `bin`.
The name never comes from an alternate href, also when the bytes are read from one: a Copernicus Data Space OData alternate ends in `…/$value` (D30), while its primary `s3://…/B04_10m.jp2` gives `B04_10m.jp2`.
A primary href that the URL policy removes still gives the name.

**Default name.**
`{key}.{ext}`; when the key already ends with `.{ext}` (case-insensitive), the name is the key.
The result passes `encode` (§4.2).
Planetary Computer Sentinel-2 L2A keys give `B04.tif`, `SCL.tif`, and `visual.tif`; Earth Search keys give `red.tif` and `nir.tif`.

**Rename rules.**
Rules come only from trusted sources: built-in provider records (§3.1) and the config.
Catalog data cannot define or change a rule.
Example, with an illustrative key form `IMG_DATA_Band_B04_10m_Tile1_Data` → `B04_10m.jp2`:

```yaml
asset_names:
  - match: {provider: copernicus_dataspace, collection: sentinel-2-*}
    rules:
      - key: IMG_DATA_Band_(?P<band>B\d[0-9A])_(?P<res>\d+)m_.*
        name: '{band}_{res}m.{ext}'
```

`match` globs apply to encoded provider and collection names; `key` is a full match on the asset key.

- Rules are tried in order, the config rules before those of the built-in provider records; the first rule whose `match` and `key` both match gives the name.
  No match gives the default name.
- `name` is a template.
  Its fields are the named groups of `key`, `key` itself, `ext`, and `common_name` (from `eo:bands` or STAC 1.1 `bands`).
  A field name is a plain identifier; attribute and index access (`{x.y}`, `{x[0]}`) is refused when the config loads.
  A template that refers to a field without a value does not apply, and the next rule is tried.
- Asset keys are matched only when they are at most 1024 characters long.
- The config is refused at load when a `key` is not a valid regular expression or a `name` field is not a plain name; `/.stac/config.json` shows the loaded rules.
- When two assets of one item get the same name, neither gets a file in the item directory; both stay readable in `assets/{key}/`, and the error log names them.

Collection assets get only `assets/{key}/data.{ext}`, because a file in the collection directory could conflict with item IDs.

### 8.2 Read strategy

The `access` file reports the strategy for the asset.

| Strategy | When | Behavior |
| -- | -- | -- |
| `range` | The server answers a Range request with 206 | Ranged reads through the block cache (§13). |
| `spool` | The server ignores Range (answers 200) | The body of that 200 streams into the disk spool, so the object is downloaded once; reads serve from the spool. Objects above `max_spool_bytes` (default 2 GiB) fail with `EIO`, before the body is read when the reply declares its length. |

`access` also notes when a TIFF asset is not marked cloud-optimized, because ranged reads then work but are inefficient.
Detection happens on the first read and is cached per URL.

Response validation (D22), on every read:

- Range requests send `Accept-Encoding: identity`, so offsets refer to the stored bytes.
- Range requests use closed ranges (`bytes=a-b`) only; the size comes from `Content-Range` or `size` (§8.3).
  MET Norway NBS answers 400 to a suffix range (`bytes=-65536`) and 206 to the equal closed range (observed 2026-12-05).
- A 206 is accepted only when `Content-Range` is present and starts at the requested offset.
  The body must hold exactly `min(offset + length, total) - offset` bytes; a short body is an error, not a short read.
- A 200 to a Range request means the server ignores Range: the strategy becomes `spool`.
- A 416 to a Range request inside the known size, without `Content-Range: bytes */{size}`, means the server refuses ranges for this object: stacfs sends one request without Range, and the strategy becomes `spool`.
  A 416 with that header is a read past the end, and an error.
  Observed 2026-12-05: the Copernicus Data Space `Product` asset (a zip that the server assembles per request) answers every Range request with 416 and code `DAT-ZIP-116`, "Range requests are not supported for multi-object downloads"; a GET without Range answers 200 with `Content-Length` (67 086 418 bytes for one item).
  When the declared length is above the limit (`max_spool_bytes`; current code: `max_full_bytes`, 256 MiB, held in memory), the read fails before the body is read.
  A body without a declared length stops at the limit.
- Any status other than 200, 203, or 206 is an error, also when the body is not empty (Digital Earth Australia answers a bot challenge with 202 and an empty body).
- A redirect to another origin that ends in `text/html` is an authentication page, not data (USGS LandsatLook redirects asset reads to a login page that answers 200).

All observed range-capable providers answer 206 also without `Accept-Ranges` (swisstopo), so range support is detected from the response, not from headers.

### 8.3 Size

`st_size` of an asset data file comes from, in order:

1. the asset's `file:size`,
2. one cached HEAD request (single-flight per URL); when it states no size, a one-byte range read,
3. when the range read fails with a 5xx status, a plain GET; reads of that object then go through the spool.
   A body that declares no length, or at most 1 MiB, goes to the spool at once; a larger one is not read, and its connection closes, so a `stat` never downloads a large object,
4. the spool, for objects without `Content-Length` and below `max_spool_bytes`.

If none succeeds, `getattr` fails with `EIO`.
An object that does not exist (HTTP 404 or 410) gives `ENOENT`.
The size cache keeps the absence, so that a walk does not ask the server again for each lookup.
Another failure is kept for `failure_ttl_seconds` (default 60), so that one `ls -l` sends at most one failing request per object, and a temporary failure ends soon.
A size request of a data file marks the other data files of the same item for 5 s.
A size request of a marked file also measures the other data files of the item whose size is not known.
For files in an Azure Blob container or an S3 bucket, it first sends one object listing (List Blobs, or ListObjectsV2) of the deepest directory that holds at least two of the files, through the same signing, gate, and transport as a read.
The listing gives at most 1000 objects in a reply of at most 2 MiB; the reply is untrusted XML, parsed without a DTD, and only the sizes of the item's own file names are used.
An object that a listing gives is treated as ranged, because both stores serve ranges.
A file that no listing names, such as one beyond the first 1000 objects, gets a HEAD request in the background.
A listing that fails (refused, not XML, too large) is not sent again to its container or bucket for `item_ttl_seconds`, the lifetime of a size, and its files get HEAD requests.
Concurrent size requests of the item's files join one listing.
So one `stat`, or a GDAL open of one file, sends one request, and the batch starts only when a second file of the item is asked for.
These requests run at most `max_connections_per_host` at once, and the per-host limit still applies to each.
A lookup of a sibling while its request runs waits for that request, so `ls -l` of an item waits for about two round trips, not one per file.
A listing never starts a size request (§11).
stacfs never reports size 0 for a real object, because GDAL then treats the file as empty.

### 8.4 Read coalescing

Ranged reads are aligned to 256 KiB blocks and cached in the block cache.
Every file reports `st_blksize` 262144, and `statfs` reports `f_bsize` 262144, so a tool that sizes its reads by the block size reads whole blocks.
Kernel readahead adds further coalescing.
Block size and cache size are calibrated by measurement (§19).

Kernel readahead cannot grow beyond the kernel's own limit (`max_readahead`, 128 KiB here; the INIT reply can only lower it), and the kernel sends reads of at most 256 KiB.
Over a link with a long round trip, a copy is then bound by latency, not by bandwidth.
stacfs therefore fetches ahead in the background for sequential reads of each open file handle (`stacfs/data/prefetch.py`).
A read itself fetches only the missing blocks of its own bytes, or of the TIFF tiles that hold them:

- When block 0 of an object is cached, stacfs reads the tile tables (`TileOffsets`, `TileByteCounts`) of its TIFF or BigTIFF image directories from that block (`stacfs/data/tiles.py`).
  It follows at most 64 image directories, and it stops at the first directory or table that is not inside block 0.
  A COG keeps all of them at its start, so the map holds the tiles of the full image and of every overview.
  Bytes that are no tiled TIFF give an empty map; the map of a URL is kept for `item_ttl_seconds`, like its size.

- A read whose first and last byte lie in tiles fetches the missing blocks from the start of the first tile to the end of the last, in one request, when that span is at most 8 MiB.
  GDAL reads a tile in several parts, and a later part then sends no request.
  Any other read fetches only the blocks of its own bytes.

- Reads of whole tiles count tiles, not blocks, in a streak of their own: they never start the next-block prefetch, and they start a window only after 8 tiles that are consecutive in file order.
  The tiles of one window of a COG lie close together in the file, so the block streak would start a window that the reader never uses.

- A read continues the streak of its handle when it starts in the block where the last counted read ended, or in the next block; the streak counts the consecutive blocks that its reads cover.
  A streak of at least 2 reads that covers 3 blocks turns prefetch on.
  One read never turns it on, so data at a block border, or one large read, starts nothing.
  The kernel sends the reads of `cat` and `cp` as 1 MiB reads (measured 2026-12-06); their second read already covers 8 blocks.

- Each step comes at most 10 s after the one before; a slower step starts a new streak.
  A reader slower than about 25 KB/s (one block in 10 s) therefore gets no prefetch.

- A read inside the block where the last counted read ended neither counts nor resets; a read that starts in any other block starts a new streak.

- When prefetch is on, a read whose last byte is in the second half of its block starts a background job for the next block, if that block is inside the object and neither cached nor being fetched.

- From a streak that covers 8 blocks (2 MiB) on, one background request fetches a window of up to 32 blocks (8 MiB) after the last block prefetched for the handle.
  The next window starts when fewer than 16 prefetched blocks lie ahead of the read, so the reader never waits for a window that it could have started earlier.
  Blocks that are cached or being fetched are left out; a window spans from its first to its last missing block.

- Each block of a window goes into the block cache as soon as it is complete, so a read waits for its block, not for the whole window.

- stacfs counts the open file handles of each object.
  When the last one closes, a running window stops at its next block border, unless at most 1 MiB of it is left; the rest of the reply is then not read, and the connection closes (§9.4).
  A window whose object has no open handle when its job starts is not sent, unless it is at most 1 MiB.

- Only objects with the `range` strategy get prefetch.

- The job claims its block (§13) only when a worker starts it.
  A queued job whose block a read has fetched does nothing, and a read never waits for a queued job.
  A failed job leaves the block missing, so the next read fetches it.

- Prefetched blocks that no read has used yet take at most a quarter of the block cache; while this budget is full, no new prefetch starts, and a window is cut to the room that is left.
  A block leaves the budget at its first read, or when the cache evicts it.

- Four `stacfs-ahead` workers run the jobs; unmount drops the waiting jobs.

- A prefetch waits for a host slot (§9.4) while a normal request waits for one, so it never delays a read that a caller waits for.

Measured on 2026-12-06 on Planetary Computer (`sentinel-2-l2a` `B04.tif`, 179.6 MB, from Europe), median of 5 runs with an empty cache, against the version before 256 KiB blocks and background prefetch:

| Read | Before | Now | `curl` |
| -- | -- | -- | -- |
| `cat` of the whole file | 5.55 s, 24 requests | 5.29 s, 27 requests | 5.05 s, 1 request |
| rasterio, whole band | 8.50 s, 22 requests | 5.80 s, 25 requests | — |
| rasterio, one 512×512 window | 1.24 s, 5.0 MB | 1.10 s, 10.7 MB | — |
| 512 reads of 4 KiB in 1 MiB | 0.48 s, 2.9 MB | 0.40 s, 1.6 MB | — |

The link gives about 36 MB/s to one `curl`, and 2, 4, or 8 parallel ranged `curl` processes get no more, so parallel windows cannot make a large read faster.
During `cat`, the windows move data at the link rate; the difference to `curl` is the start, where the first reads wait for their own requests before a streak starts the windows.
The daemon used 1.25 s of CPU time for the 5 s `cat`.

Tile fetch, measured on 2026-12-07 with the same file and method (median of 5 runs; data requests, data MB):

| Read | Blocks only | Whole tiles, tile streak |
| -- | -- | -- |
| `cat` of the whole file | 5.23 s, 25 requests | 5.48 s, 31 requests |
| rasterio, whole band | 6.44 s, 25 requests | 6.35 s, 21 requests |
| rasterio, one 512×512 window | 1.31 s, 10.7 MB | 1.31 s, 5.0 MB |
| rasterio, overview 1/16 | 0.84 s, 1.0 MB | 0.91 s, 1.0 MB |
| 512 reads of 4 KiB in 1 MiB | 0.42 s, 1.6 MB | 0.45 s, 1.6 MB |

Whole tiles halve the bytes of a window read, at the same time.
`cat` starts its windows after 8 tiles (about 12 MB of this file) instead of 8 blocks, and is about 5% slower.
Two other rules were measured and rejected: whole tiles with the block streak (11.0 MB for the window read), and whole tiles that never start a window (11.45 s and 305 requests for the whole band).

### 8.5 VRT files (D2, option 2)

`vrt/` provides GDAL VRT files whose sources are mount paths, not URLs.

- `vrt/` is listed in an item directory that shows at least one asset.
- `vrt/true_color.vrt` uses one-band assets with the common names `red`, `green`, and `blue` (from `eo:bands` or STAC 1.1 `bands`).
  Among several assets with one common name, the finest grid wins, then catalog order.
  The file is listed only when the VRT can be built; building reads metadata only, so a listing sends no request.
- `vrt/{k1}+{k2}+….vrt` resolves for any combination of shown assets, in the given band order; it is not listed.
  Asset keys are encoded (§4.2), and a `+` inside a key is written as `%2B`.
- An asset gives one VRT band per entry of `raster:bands` (or STAC 1.1 `bands`), with `SourceBand` 1, 2, ….
  The band description is the encoded asset key; a band with the common name `red`, `green`, or `blue` gets that color interpretation.

Each band is a `SimpleSource` with `<SourceFilename relativeToVRT="1">../assets/{key}/data.{ext}</SourceFilename>`.
GDAL opens the VRT, then reads every source through the mount.
No URL and no credential appears in a VRT.

The VRT grid comes from STAC metadata only:

- shape and geotransform from `proj:shape` and `proj:transform`,
- CRS from `proj:code`, `proj:epsg`, or `proj:wkt2`,
- data type and nodata from `raster:bands` or STAC 1.1 `bands`.

Asset fields win over item properties of the same name.
Each source also carries `SourceProperties` (size and data type), so GDAL can defer opening a source until it reads from it.

The VRT covers the union of the source extents with the finest pixel size; coarser or shifted sources are placed through `SrcRect` and `DstRect`.
Only north-up grids without rotation are accepted.
Assets with different CRS, or with missing metadata, make the VRT resolve to `ENOENT`, and the reason goes to the error log.
stacfs does not probe file headers to build VRTs.

**Band table.**
Some catalogs give no data types: Planetary Computer Sentinel-2 L2A assets have `eo:bands` but no `raster:bands`.
For these assets, a trusted band table gives the data type and nodata of each band.
Rows come from the built-in provider records (§3.1) and the config; catalog data cannot define or change a row.

```yaml
asset_bands:
  - match: {provider: ms_planetary_computer, collection: sentinel-2-l2a}
    rules:
      - key: B0[1-9]|B1[0-2]|B8A|AOT|WVP
        bands: [{data_type: uint16, nodata: 0}]
```

- Rows are tried in order, the config rows before those of the built-in provider records; the first row whose `match` globs and `key` (a full match) both match gives the bands.
- A row applies only to an asset without a `data_type` in `raster:bands` or STAC 1.1 `bands`; catalog types always win.
- A row with one band repeats for each entry of `eo:bands` or `bands`; a row with several bands is used as is.
- `nodata` is a finite number, the text `nan`, `inf`, or `-inf`, or absent; YAML `.nan` and `.inf` are refused.
  The config is refused at load when a `key` is not a valid regular expression, `bands` is empty, or a band has an unknown `data_type` or another field.
- The built-in `mpc` record types the Sentinel-2 L2A bands (`uint16`, nodata 0), `SCL` (`uint8`, nodata 0), `visual` (three `uint8` bands, nodata 0), NAIP `image` (`uint8`), and Copernicus DEM `data` (`float32`).
- `/.stac/config.json` shows the config rows.

A VRT that uses a table row is listed and sized like any other VRT, without a request.
The first `open` of such a VRT checks each asset that took its types from the table: one size request and one read of the first block (256 KiB), in sequence.
The check reads the first image directory of the TIFF file (classic TIFF and BigTIFF, both byte orders) and compares the band count, the data type, the size against `proj:shape`, and nodata with the VRT.
Packed integer depths widen to the next byte width, as in GDAL (Sentinel-2 bands have 15 bits).
On a mismatch, or when the file is not a TIFF file, `open` fails with `EIO`, and the error log names the VRT, the asset key, and the difference.
The header bytes are untrusted: they are only parsed within their length and compared; no header text reaches the error log or the VRT.

Catalog values reach GDAL through the VRT, so they are checked before use:

- The CRS comes from the first of `proj:code`, `proj:epsg`, and `proj:wkt2` that is present.
  A code must have the form `AUTH:CODE`, and WKT must start with a CRS keyword, so GDAL never reads the value as a file name or a URL.
- Numbers must be finite, sizes must be positive, and data types come from a fixed table (`other` and `float16` are refused).
- Source paths are built only from encoded asset keys (§4.2) and the checked extension (§8.1), so they stay inside the item directory.
- ElementTree writes the XML, so catalog text cannot change its structure.

### 8.6 Href redaction (D9)

Every `href` served to the agent is redacted.
This covers the `href` file and every `href` field in served JSON (`links`, `assets`, `results.geojson`).

- Every query-parameter value is replaced by `REDACTED`; parameter names stay.
- User info (`user:password@`) is removed.

Fetches use the original href.
Redacted hrefs serve provenance only; the agent reads data through the asset data files and `vrt/`.

### 8.7 Unpacked product trees (D32)

A trusted rule in a built-in provider record can show the contents of a packed product as a directory.
Catalog data cannot create or change such a rule.
Two built-in records have such rules: `copernicus_dataspace` for the asset `Product`, from the OData listing (below), and `met_nbs` for zip assets (D34, below).
The `copernicus_dataspace` rule:

```
{id}/
├── Product/                         unpacked product
│   └── S2C_MSIL2A_….SAFE/
│       ├── manifest.safe
│       ├── MTD_MSIL2A.xml
│       ├── GRANULE/…/IMG_DATA/R10m/T55QDV_…_B04_10m.jp2
│       └── …                        HTML/, DATASTRIP/, QI_DATA/, …
├── B04_10m.jp2  …                   asset data files as before (§8.1)
└── assets/Product/data.zip          the zip, still readable (§8.1)
```

- **Availability.** The rule applies when the `Product` href, after normalization, has the origin `https://download.dataspace.copernicus.eu` and the path `/odata/v1/Products({uuid})/$value`, with a lowercase UUID.
  Then the item directory lists `Product/` and does not list `Product.zip`.
  Any other href form gives no tree, and `Product.zip` is listed as usual.
  The decision uses the href only, so listing an item directory costs no request.
- **Listing.** A tree directory at path `n1/…/nk` is listed with `GET https://download.dataspace.copernicus.eu/odata/v1/Products({uuid})/Nodes(n1)/…/Nodes(nk)/Nodes`, one request when the directory is first looked up or listed.
  The listing needs no login, and stacfs sends no token with it: listings go through a second fetcher that holds no credentials, with its own per-host request gate.
  The JSON key `result` holds the entries; an entry with `ChildrenNumber` above 0 is a directory, and other entries are files of size `ContentLength`.
  Listings are cached like catalog documents.
- **Names.** Node names are untrusted catalog data.
  A name that does not match `[A-Za-z0-9][A-Za-z0-9._-]{0,254}` is not listed, and the error log gives the tree directory and the number of such entries, never the names; so a node name never needs encoding in the file name or in the OData key.
  Entries without a non-negative integer `ContentLength` and `ChildrenNumber` are left out in the same way.
  Request URLs are built only from listed names, never from a name in a lookup.
- **Reads.** A file reads `…/Nodes(n1)/…/Nodes(nk)/$value` with the bearer token of D30 on the download origin, and ranged reads (§8.2).
  The asset alternates of D30 have the same form and answer 206 (§19.1).
- **Failure.** When a tree listing fails, the lookup fails with `EIO`.
  With `--cdse-zip`, the error log names `assets/Product/data.zip` as the remaining path to the bytes; reading the zip spools all of it (§8.2).
  With `--no-cdse-zip`, the error log says that `--cdse-zip` makes the zip readable.

**On-demand zips of `copernicus_dataspace` (D36).**
An asset of `copernicus_dataspace` whose normalized href has the origin `https://download.dataspace.copernicus.eu` and the path `/odata/v1/Products({uuid})/$value` is an on-demand zip: the server assembles it per request and refuses Range (§8.2), so every read spools the whole product.

- `--no-cdse-zip` (default): stacfs neither lists nor resolves such an asset.
  `{id}/{key}.zip`, `{id}/Product.zip`, and `{id}/assets/{key}/` give `ENOENT`, and `assets/` does not list `{key}`.
  The unpacked tree (D32) is not affected.
  The item's `item.json` keeps the asset with its redacted href (§8.6).
- `--cdse-zip`: the asset is shown as in D32: `assets/{key}/data.zip`, and `{key}.zip` when the tree is not available.
- The decision uses the href only and costs no request.
  `/.stac/config.json` shows the value of `cdse_zip`.

Observed 2026-12-05 on one Sentinel-2 L2A product: the tree has 14 directories and 95 files and needs 14 listing requests (0.7 s); the STAC item has 47 assets.
The 67 086 418-byte zip of the same product holds the same 95 files with equal names and sizes (contents not compared), so for this product the zip holds no information that the tree lacks (D32).

#### Zip products of `met_nbs` (D34)

The `met_nbs` record shows each zip asset as a directory with the name of its data file, `product.zip/`, instead of the file.

```
{id}/
├── product.zip/                     members of the zip as files
│   └── S2A_MSIL2A_….SAFE/
│       ├── manifest.safe
│       └── GRANULE/…/IMG_DATA/R10m/T35XMH_…_B02_10m.jp2
└── assets/WWW:DOWNLOAD-1.0-http--download/data.zip   the zip bytes (§8.1)
```

- **Availability.** The rule applies to an asset whose data file name (§8.1) ends in `.zip`.
  The decision uses the name only, so listing an item directory costs no request and does not open the zip.
- **Member attributes.** The first lookup or listing inside `product.zip/` reads the end of the zip with one closed range request of the last 1 MiB through `fetch.py` (D22); a larger central directory takes one more request.
  The standard-library `zipfile` parses it from a read-only file object over these bytes; stacfs never gives a URL to `zipfile` or fsspec.
  stacfs caches the attributes of every member: index, path, size, compressed size, compression method, flags, local header offset, CRC-32, and modification time.
  Later listings, lookups, and `stat` calls use the cache and send no request; they never start an extraction.
  The cache key is the zip URL and its total size (§8.3); another total size reloads the central directory and drops the extracted members.
  The cache follows the catalog TTL.
- **Order.** A directory inside `product.zip/` lists its entries in the order of their first member in the zip (local header offset), not by name.
  `ls` sorts by name; `ls -U`, `find`, and `os.scandir` keep the zip order.
- **Names.** Member paths are untrusted.
  Each path component must match `[A-Za-z0-9][A-Za-z0-9._-]{0,254}`; a member with another component (empty, `.`, `..`, or other characters) is not listed, and the error log names the item.
  Directories come from the member paths.
  Member paths never become local paths: extracted members are stored as `{cache_dir}/mounts/{m}/zips/{n}/{index}` (§13), where `n` is a counter per zip in this mount.
- **Extraction.** `open` of a member that is not yet extracted starts one stream from the member's local header offset to the end of the member data, before the central directory.
  The stream asks for consecutive closed ranges of at most 16 MiB each, so a stream that ends early leaves at most 16 MiB of a reply unread (§9.4).
  One thread per zip reads the stream and extracts each member in turn into the zip cache:
  - The local header must have the zip signature, and the method and name of the central directory entry.
    Sizes and CRC-32 come from the central directory, because a local header can leave them zero (a data descriptor follows the data).
  - Method 0 (stored) is copied; method 8 (deflate) is inflated with `zlib` (raw deflate).
    Another method, or an encrypted member, fails that member.
  - Output above the size in the central directory stops the member at once, so a member cannot expand beyond its declared size.
  - After the data, the size and CRC-32 must equal the central directory values; then the member is complete.
    A mismatch fails that member, and its file is removed.
  - The stream skips members that are already complete; when the bytes to skip exceed `zip_jump_bytes` (default 64 MiB), the stream ends and a new one starts at the next member that is not complete.
  - After the last member, a new stream starts at the first member that is not complete, so the members before the opened one follow.
- **Reads.** `open` returns at once.
  A `read` waits until its member is complete and checked, then serves from the zip cache; stacfs serves no byte before the CRC-32 check.
  A read of a member that failed gives `EIO`, and the error log names the member and `assets/{key}/data.zip`.
  When `open` asks for a member that the running stream reaches within `zip_jump_bytes`, the read waits for that stream.
  Otherwise the running stream ends at once, unless a read waits for its current member, then after that member; a member it leaves partial is discarded.
  A new stream starts at the requested member; the skipped members stay in the order.
  A stream that fails is retried by the transport (§9); then it restarts at the first member that is not complete, and after the retries the waiting reads fail with `EIO`.
- **Zip cache.** The zip cache holds only extracted members on disk in the directory of the mount (§13), never the zip and never compressed data.
  It starts empty at mount and is removed at unmount.
  - It holds members of at most `max_zip_products` zips (default 3).
    Extraction of another zip drops the least recently used zip: its stream stops and its members are removed.
  - Its total size is at most `zip_cache_bytes` (default 8 GiB).
    A member that an `open` requested can remove members of the least recently used zips to fit.
    Background extraction removes nothing: it stops when the next member does not fit, and continues when space is free.
    A requested member that cannot fit gives `EIO`, and the error log names the limit.
  - A zip that has no lookup, `open`, or `read` for `zip_idle_seconds` (default 1800) is dropped.
  - A member that an open file handle holds is never removed; it is removed at `release` when its zip was dropped.
- **Failure.** When the central directory cannot be read, the lookup fails with `EIO`, and the error log names `assets/{key}/data.zip`.

fsspec stays a dependency for the transport (§9.4) and for later archive formats; `ZipFileSystem` is not used, because it cannot stream several members in one request.

Observed 2026-12-05 on one `S2A-MSI-L2A` product (903 442 735 bytes): 94 members, all deflated, all with a data descriptor; the largest JPEG 2000 member has 108 309 394 bytes and 108 325 924 compressed bytes, so deflate saves nothing.
Each NBS request waits about 2 s for its first byte.

| Measurement | Result |
| -- | -- |
| One range stream of 268 MB | First byte 2.0 s; 29.7 MB/s |
| Four parallel range streams of 67 MB each | First bytes 2.1–3.7 s; 29.4 MB/s in total, so parallel streams add nothing |
| Extraction prototype, `open` of the largest member (index 36 of 94) | Member complete, CRC-32 correct, after 4.7 s |
| The same stream to the end of the data | 58 members, 526 MB in 15.7 s (33.4 MB/s), inflate CPU 0.3 s, no CRC-32 failure |
| Random 64 KiB reads of the extracted member | tmpfs 0.022 ms; btrfs 0.013 ms in the page cache, 0.154 ms with its pages dropped; memory 0.011 ms |
| Random access in a deflated member without extraction (`zipfile` over 8 MiB range blocks) | 16 bytes at 90 % of the largest member: 5 requests, 42 MB, 11 s; fsspec HTTP: 12 requests, 105 MB, 26 s |

`zip_jump_bytes` is about the data that one stream delivers during the 2 s that a new request waits for its first byte.
A disk cache keeps reads within 0.15 ms of memory and lets the kernel reclaim page cache under memory pressure.
Stored members were not observed on NBS.

### 8.8 Not provided

Pre-signed URLs, `/vsicurl/` paths, and credentials in the agent's environment are not provided (D2).
Adding them later is additive and would need a new decision.

---

## 9. Transport, credentials, and URL policy

### 9.1 Threat model

| Element | Trust | Notes |
| -- | -- | -- |
| Config file, command line (`--map`, provider flags), built-in provider records | Trusted | Written by the operator or compiled in. The config may contain secrets. |
| Catalog JSON (API responses, static files, local root files of mapped providers) | Untrusted | May reference any URL, contain any name, and contain text aimed at the agent. The operator chooses a local root file, not its content. |
| Agent | Partly trusted | May be steered by catalog text (prompt injection). Must not obtain credentials. |
| Protected assets | — | Operator credentials, local files, internal network services. |

Requirements:

- R1: A credential is sent only to the URL prefix it is configured for.
- R2: A URL from catalog JSON cannot make stacfs read local files.
  It cannot make stacfs read internal services, unless the provider root is itself on that kind of network (§9.3).
- R3: No credential or signed URL reaches any file the agent can read.

### 9.2 Credentials (D7)

Credentials form a top-level list, matched against each request URL:

```yaml
credentials:
  - match: https://stac.internal.example.com/
    auth: {type: header, header: X-API-Key, value: '${INTERNAL_STAC_KEY}'}
  - match: s3://my-bucket/stac/
    auth: {type: aws_profile, profile: stac-reader}
```

- Scheme, host, and port must be equal; the path must start with the `match` path at a `/` boundary.
- The longest matching prefix wins.
  A URL with no match is fetched without credentials.
- Credentials are matched again on each redirect hop.
  A credential never follows a redirect to a different origin.
- A credential is never sent over `http://` unless its entry sets `allow_insecure: true`.

This replaces the per-catalog `auth` block of the original specification.
Asset hosts often differ from catalog hosts; a per-catalog credential would leak to them.

**Token credentials (D21).**
Some providers issue short-lived tokens that must be added to each asset URL.
Microsoft Planetary Computer is the first:

```yaml
credentials:
  - match: https://*.blob.core.windows.net/
    auth: {type: planetary_computer, subscription_key: '${PC_SDK_SUBSCRIPTION_KEY}'}  # key optional
```

- A `match` host may start with `*.`.
  It then matches any host that ends with the rest of the pattern at a label boundary.
  A wildcard is allowed only with `https`.
- For each request URL `https://{account}.blob.core.windows.net/{container}/…`, stacfs gets a token from `GET {token_url}/{account}/{container}` (default `https://planetarycomputer.microsoft.com/api/sas/v1/token`).
  The response holds `token` (a SAS query string) and `msft:expiry`.
  The token request has the same retries as other requests (§9.4); the token endpoint answers 429 when many mounts start in a short time.
- `account` and `container` must be valid Azure names (account `[a-z0-9]{3,24}`, container 3–63 characters of `[a-z0-9-]`) before they are put into the token URL.
  A URL that fails this check is fetched unsigned.
- Tokens are cached per `(account, container)` and replaced `token_refresh_margin_seconds` (default 300) before `msft:expiry`.
  The cache is thread-safe; one token request per container is in flight at a time.
- **Early renewal:** the replacement runs in the background, and requests keep the held token meanwhile.
  A request waits for a new token only within 30 s of the expiry, or when no token is held.
  The same rule applies to the CDSE login and to credential commands.
- The optional subscription key is sent only to the token endpoint, in the `Ocp-Apim-Subscription-Key` header.
  It is never sent to the STAC API or to blob storage.
- A URL that already has a `sig` query parameter is not signed again.
- A token response without `token`, without `msft:expiry`, or with an expiry without a time zone is an error, not an unsigned fallback.
- Signing happens inside `fetch.py`, immediately before the request.
  The signed URL is never stored in a cache key, a served file, `status.json`, an exception message, or a log line (R3, §9.5).

**Copernicus Data Space login (D30).**
Copernicus Data Space data needs an account (§19.1).
stacfs logs in with the account's username and password, and reads data through the HTTPS OData alternate of each asset with a bearer token.

| Item | Rule |
| -- | -- |
| Sources | Per value, the first source that has it: `--cdse-user` / `--cdse-pass`, then the process environment (`CDSE_USERNAME`, `CDSE_PASSWORD`), then `.env.local`, then `.env`. |
| `.env` files | Read from the working directory at mount start, and only from it, never from a parent directory; `--no-dot-env` (`-E`) leaves both unread, for a working directory that someone else controls (default: `--dot-env`, `-e`). Parsed with `python-dotenv` (`dotenv_values`; PyPI 1.2.4, BSD-3-Clause, released 2026-10-01; checked 2026-12-05), never executed or sourced. The login reads `CDSE_USERNAME` and `CDSE_PASSWORD`; the config file reads the names of its `${NAME}` references (§9.5). No name is exported. A file that group or other users can read gives a warning on stderr. |
| Missing values | Only one of the two values → the mount stops with an error that names the missing option or variable. Neither value → no login; data reads of `copernicus_dataspace` fail with `EACCES`, and `access` says "CDSE login not configured". |
| Login | OpenID Connect password grant: `POST https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token` with `client_id=cdse-public`. TLS verification on; redirects not followed. The first login happens at mount when the provider is enabled and both values are present. A failure gives a warning, and the mount continues with catalog access. |
| Refresh | The access token is replaced `token_refresh_margin_seconds` before `expires_in` with the refresh grant, in the background (§9.2 early renewal). When the refresh token has expired or the refresh fails, stacfs logs in again with the password, in the request that needs the token. One background refresh is in flight at a time. |
| Wrong credentials | A password grant that answers `invalid_grant` or another 4xx disables the login until unmount, so that stacfs does not lock the account by repetition. Data reads then fail with `EACCES`, and `access` gives the error code. Two-factor accounts are not supported; their error says so. |
| Token use | `Authorization: Bearer` only on `https://download.dataspace.copernicus.eu/` (credential matching above; never on a redirect to another origin). A data read that answers 401 gets one new token and one retry. |
| Data href | For `copernicus_dataspace`, the data file reads `alternate.https.href` (alternate-assets extension) when the login is configured. The `s3://eodata` href is used only with configured CDSE S3 keys (§9.6). Both hrefs pass normalization and URL policy. |
| Connections | At most 4 concurrent connections to the download host, the CDSE per-user limit. |
| Secrets | The username, password, access token, and refresh token are kept in memory only. They never appear in a log line, an exception message, a served file (`config.json`, `status.json`, `access`), a cache key, or the disk cache. Login errors give only the HTTP status and the OAuth `error` code. |

Observed on 2026-12-05 with a test account: login 200, access token 1800 s, refresh token 3600 s, refresh 200; a ranged read of the OData `$value` of `B04_10m` answered 206 with `Content-Range: bytes 0-15/7048503`, without a redirect; the same read without a token answered 401.

**Credential commands.**
An operator command prints a token for a prefix, for example a cloud CLI:

```yaml
credentials:
  - match: https://data.example.com/
    auth:
      type: command
      command: [/usr/bin/gcloud, auth, print-access-token]
      header: Authorization   # default
      scheme: Bearer          # default; '' sends the token alone
      ttl: 3000               # optional: seconds, when the output states no lifetime
      timeout: 30             # default: seconds
```

| Item | Rule |
| -- | -- |
| Origin | Only the config file can name a command. Catalog JSON, paths, and the agent cannot add one or change its arguments; no request value is put into them. |
| Run | `argv` list without a shell; the environment and working directory of the mount; no other open file of the mount (`close_fds`); standard input and standard error are those of the mount. A command that runs longer than `timeout` is killed. |
| Output | Standard output in UTF-8; output longer than 64 KiB is refused after the command ends (it is read in full, so the trusted command bounds the memory). Whitespace is stripped first. Output that then starts with `{` is a JSON object with a string `token` and an optional positive `expires_in` in seconds; other keys are ignored. Any other output is the token. A token is one or more visible ASCII characters (0x21–0x7E), so it cannot end a header line. |
| Header | `header` (an HTTP token, default `Authorization`) gets `{scheme} {token}`, or the token alone when `scheme` is empty. |
| First run | At mount start, for each command in list order. A failure stops the mount with the reason. A command that asks for input (for example two-factor) asks while the operator is present. |
| Renewal | The command runs again `token_refresh_margin_seconds` before the lifetime ends (at most half the lifetime), in the background (§9.2 early renewal), and at the next request after a 401 (one retry per request). It runs at most once per 30 s; a 401 within 30 s of a run retries once with the held token, because the refused request can have carried an older one. Without a lifetime, a token is used until a 401. A failed run keeps an unexpired token. |
| Failures | Nonzero exit, timeout, a program that cannot start, or refused output give `EACCES` for requests under the prefix. Messages and the log name the prefix and the failure kind (exit status, timeout, `strerror`, or the refused form), never an argument or the output. |
| Trust warnings | At mount start, with a command in the config: a config file that another user owns or that group or other users can write, and a program without an absolute path (resolved through `PATH`), each give a warning; the mount continues (owner decision, 2026-12-06). |
| Secrets | The token and the arguments are kept in memory only, are hidden from reprs, and never appear in a log line, an exception message, a served file, or a cache key. `/.stac/config.json` shows the prefix and `type: command` only. |

### 9.3 URL policy (D8)

**Normalization (D26).**
`stac/normalize.py` processes every STAC document when it is loaded, before any of its hrefs is used or served (for search pages and collection lists, each member too):

- Each href in `links` and `assets` is resolved against the URL the document was read from, not against its `self` link, to an absolute URL.
- An href that resolves to a local file is removed from the normalized object: a `file` URL, an absolute path, or a relative href in a local document.
  The error log names the document and the link relation or asset key.
  A local root document can therefore refer only to remote objects.
- An asset without an href after this step gets no data file.

The local root file of a mapped provider is the only local file that stacfs reads for catalog data.
It is named by the trusted command line or config, its real path is resolved once at mount, and it is read with the `max_json_bytes` limit.

The fetcher (`net/fetcher.py`) checks every URL on every redirect hop before it opens it; the guarded transport (`net/transport.py`, `net/guard.py`) checks the scheme and the connected address.
Credentials are configured only for the schemes below, so no credential can open another scheme.

**Address categories** (`net/reach.py`) form a chain: loopback, private, public.

| Category | Addresses |
| -- | -- |
| Loopback | `127.0.0.0/8`, `0.0.0.0`, `::1`; also a local root file |
| Private | `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7` (RFC 1918 and unique-local) |
| Public | Global unicast addresses |
| None | Link-local (including `169.254.169.254`), shared (`100.64.0.0/10`), multicast, reserved, and unspecified (`::`) addresses: always refused |

IPv4-mapped IPv6 addresses take the category of their IPv4 address.

Each provider has the category of its root (`net/rooted.py`): the highest category among the addresses of the root host, resolved once at mount (§3.1).
An `s3`, `gs`, or `az` root is public and is not resolved.
A provider reaches its own category and the categories below it, never a higher one:

| Provider category | `https` reaches | `http` reaches |
| -- | -- | -- |
| Public | public | nothing |
| Private | public, private | private |
| Loopback | public, private, loopback | private, loopback |

So a private catalog can link to public data and to other private hosts, but not to `127.0.0.1`.
A public catalog reaches public `https` hosts only.

Each category has its own HTTP client, transport, and connection pools (`cli/clients.py`), so a connection that one category may use is never handed to another.
The fetchers of all categories share the credentials, the per-host limits, and the spool (`Fetcher.scoped`).

- **Schemes:** `https`, and `http` as in the table above.
  An `s3` or `gs` URL is mapped to its public `https` endpoint first.
  An `az` or `abfs` URL is read only through a matching `Storage` credential (§9.4); without one it is refused.
  `file`, `ftp`, local paths, and all other schemes are never allowed for a URL from catalog JSON (D26).
- **Hosts:** the transport resolves each host itself and connects only to an address of a category that the provider reaches.
  The check applies to the address actually connected, so DNS rebinding cannot bypass it.
  An earlier `allow_private_hosts` config key is refused at load with a pointer to this section.
- **Redirects:** at most 5; each hop passes the same policy.
- **Size:** JSON responses above `max_json_bytes` (default 64 MiB) are refused.

A refused URL fails the dependent operation with `EACCES`, and the reason goes to the error log.

### 9.4 Transport (D14)

`stacfs/net/fetcher.py` exposes one class, `Fetcher`, with four operations:

- `json(url, payload=None)`: a JSON object, by GET or by POST of `payload`, within `json_bytes`.
- `read(url, window)`: the bytes of a window, or `None` when the object must be spooled (D22).
- `size(url)`: the object size from HEAD, else from a one-byte range read, else from the headers of a plain GET when the range read fails with 5xx (§8.3).
- `download(url, sink, limit)`: the whole object, written to an open file.

**fsspec is the transport for credentialed object stores.**
`relay.py` relays each call to fsspec with as little code as possible: a window read maps to `cat_file(url, start, end)`, a size to `size(url)`.
stacfs does not implement request signing, credential chains, or retries that the fsspec backends (s3fs, adlfs, gcsfs) already provide.
The custom S3 SigV4 code of the earlier code base is removed.
Exception: token credentials (§9.2, D21).
Their tokens expire, so they cannot be fixed `storage_options`; the fetcher adds the current token to the URL or headers immediately before each request.
This is the only signing stacfs owns.

Each `Storage` credential (§9.2) becomes the `storage_options` of one fsspec filesystem instance.
The fetcher selects the credential by longest-prefix match, so a credential reaches only its prefix.
Object-store URLs with no match are read anonymously over HTTPS (below).

**Fallbacks, in this order:** obstore, then httpx2.
A fallback is used only for a case where fsspec is a bad match, and only after that case is shown by a test or measurement.
Each use of a fallback is recorded in this section with its reason.

Checks required before P1.5 is complete:

1. Confirm in the package registry that fsspec and the selected backends exist, are maintained, and are the intended packages.
2. Show that the URL policy (§9.3) applies to the address that is actually connected, including after redirects.
   For HTTP, the candidate mechanism is a custom resolver in the aiohttp connector passed through `client_kwargs`.
   If no mechanism works for a protocol, the DNS-rebinding gap is a residual risk for that protocol (§9.6).
3. Show that redirects to a different origin do not carry the instance's credentials.

**Recorded fallback: httpx2 for HTTP(S) and anonymous object stores.**
fsspec remains the transport for object-store URLs that match a `Storage` credential (`stacfs/net/relay.py`).
All other URLs go through httpx2 with the `Guarded` transport (`stacfs/net/transport.py`); anonymous `s3://` and `gs://` URLs are mapped to their public HTTPS endpoints first.
Evidence for the fsspec mismatch (fsspec 2026.9.0, `fsspec/implementations/http.py`):

- `_cat_file` with a range returns the whole body of a `200` reply without its status, so a server that ignores `Range` is not detected (D22), and a range read of a large object loads all of it into memory.
- The HTTP filesystem needs aiohttp, which is not installed; check 2 would need a custom aiohttp resolver for each connector.
- The filesystem logs request URLs at debug level, which can carry signed queries (§9.5).

Evidence against obstore (0.12.1): its `ClientConfig` has proxy, timeout, `allow_http`, and `randomize_addresses` options, but no resolver or connect hook, so check 2 cannot be met.
httpx2 meets the checks:

1. The `Guard` network backend resolves each host itself and connects only to addresses of the categories its provider reaches (check 2, tested against a local server).
2. Redirects are followed by hand; each hop is checked against the URL policy and matched against the credentials again (check 3, tested).
3. Residual dependency: `Pooled`, a subclass of `httpx2.HTTPTransport`, replaces the inherited `_pool` attribute to install the backend.
   The guard tests fail if a httpx2 release changes this attribute.

Requirements on any transport, observed on real providers (§19.1):

- **Retries:** connection errors and HTTP 408, 429, 500, 502, 503, 504 are retried up to `max_retries` with exponential backoff.
  `Retry-After` (seconds or HTTP date) replaces the backoff, and stacfs waits 1 s longer than it states, so the retry comes after the server's limit has reset.
  A value above `max_retry_after_seconds` (60) fails at once instead of blocking a FUSE call; a value of exactly 60 waits 61 s.
  Other statuses fail at once, with the status in the error (Copernicus Data Space answers 429 under load).
- **Limits:** `timeout_seconds` (30) for each connect, read, and write; `max_redirects` (5) per request; `max_connections_per_host` (16), lower for named hosts such as the Copernicus Data Space download host (4).
  When a host has no free slot, waiting normal requests get the next free slot before waiting background prefetches (§8.4).
- **Connection reuse:** the pool keeps a connection only when its reply was read to the end, and for at most 90 s without use; a connection that the server closed first is not reused.
  A reply that is closed unread (a redirect, a 401 before a retry, a retried status, an error, a one-byte size read) is first read to its end when its body declares and holds at most 64 KiB.
  A whole object that a request got without asking for it goes to the spool, read to its end, so the read that needs it sends no second request and the connection stays:
  the body of a range read answered with 200 (§8.2), and the body of the plain-GET size fallback when it declares no length or at most 1 MiB (§8.3).
  A range reply that its reader stops early (a zip stream that ends, a prefetch window whose file closed) is read to its end when at most 1 MiB of it is left.
  A larger rest closes its connection, so no request reads more than 1 MiB that it does not need.
  The other closes are required: a transport error, a timeout, and a reply that breaks a size limit.
- **HTTP/1.1 only:** HTTP/2 is not used.
  On MPC, only the API host offers it, and it gave no gain in 5 rounds (2026-12-06): item reads, searches, page walks, `ls -l` of an item, and a rasterio window were within the spread of HTTP/1.1.
  It only saved connections, and it would add the `h2` parser of untrusted frames to the dependencies.
- **Anonymous S3:** an `s3://bucket/key` href without configured credentials is read over HTTPS from the bucket's own region.
  The region comes from the `x-amz-bucket-region` header of one HEAD request per bucket, cached for the mount (Digital Earth Africa uses the opt-in region `af-south-1`, where the global endpoint does not work).
  Bucket name and region are validated before they become part of a host name.
  A bucket with dots uses path-style URLs, because virtual-host TLS fails for it.

### 9.5 Secrets

- `${ENV_VAR}` substitution happens at config load.
  The value comes from the first source that has the name: the process environment, then `.env.local`, then `.env` of the working directory (the files of D30).
  A value is taken as written; a `${…}` inside it is not substituted again.
  A variable that no source has refuses the config with the variable's name; refusals never quote a config value.
- The repr of a credential hides its secret fields (header value, storage options, subscription key, command arguments, and command tokens).
- `/.stac/config.json` and logs redact auth fields, URL user info, and query-parameter values.
- Transport errors name the URL without its query and fragment, and the failure as an HTTP status or exception type.
  They do not chain the transport exception, because its text contains the full, possibly signed, URL.
- `--cdse-pass` puts the password into the process arguments, which other local users can read (`ps`, `/proc/{pid}/cmdline`) while the mount runs, and into shell history.
  stacfs accepts it, prints a warning without the value, and `--help` recommends the environment or `.env`.
- Debug logging of HTTP libraries is never enabled for requests to the CDSE identity server, because request bodies hold the password.

### 9.6 Residual risks

| Risk | Disposition | Owner |
| -- | -- | -- |
| Catalog text steers the agent (prompt injection). | Not preventable by a filesystem. Impact is limited by R3. | Operator of the agent |
| Secrets inside non-`href` JSON fields. | Not redacted. | Catalog provider; documented in `/llms.txt` |
| Agent copies data out through its other tools. | Out of scope. | Operator of the agent |
| DNS rebinding, if a transport cannot check the connected address (§9.4 check 2). | Open until P1.5. | Project owner |
| The block cache and the spool are keyed by URL and shared by all provider categories. Bytes that a private or loopback provider read can be served to a public provider that links to the same URL, without a connection. | Accepted at the owner's request: the public catalog must already know the internal URL, and the bytes come only from the cache. | Project owner |
| The fsspec filesystems of `Storage` credentials connect without the `Guard`, so their endpoints are not checked by category. | Accepted: the operator configures each endpoint, and only URLs under a credential prefix reach them. | Operator |
| An `s3://` href names a bucket of a non-AWS S3 service. Copernicus Data Space hrefs are `s3://eodata/…` on `eodata.dataspace.copernicus.eu`; an AWS bucket named `eodata` also exists and belongs to someone else. | Reduced: with the D30 login, Copernicus Data Space data is read through the OData alternate, not through `s3://`. Open for CDSE S3 keys: stacfs must take the endpoint from the asset's `storage:schemes` or from the provider record, and never read a non-AWS bucket from AWS. | Project owner |
| The CDSE password stays in process memory for the whole mount, so that stacfs can log in again after the refresh token expires (3600 s). A core dump or a process with `ptrace` rights can read it. | Accepted for a user mount; the alternative is a remount every hour. | Project owner |
| `--cdse-pass` exposes the password to other local users (§9.5). | Accepted at the owner's request; environment and `.env` are the recommended sources. | Project owner |
| A custom auth header (not `Authorization`) follows a cross-origin redirect; httpx strips only `Authorization`. | Open in the current code; §9.4 check 3 covers it for the new transport. This includes a credential command with a custom `header`. | Project owner |
| Another local user who can write the config file, or a directory early in `PATH`, chooses the credential command, which runs with the operator's rights. | Accepted at the owner's request: a warning, not a refusal (§9.2). | Project owner |
| A credential command gets the full environment of the mount, which can hold other secrets (for example `CDSE_PASSWORD`). | Accepted: the operator configures the command; credential CLIs need `HOME`, `PATH`, and their own variables. | Operator |
| A hanging credential command blocks the requests to its prefix for up to `timeout` seconds; a refused token can give `EACCES` for up to 30 s. | Accepted: bounded by `timeout` and the 30 s run interval; other prefixes are not blocked. | Project owner |
| libfuse keeps one extra lookup reference for a `READDIRPLUS` entry that does not fit in the reply (open libfuse PR #1666). | Accepted: at most once per path until unmount; the node is not freed early. Track the PR. | Project owner |
| The kernel fix 9191c2c1a76a (use-after-free in `fuse_direntplus_link`, 2026-11-02) is not in Linux 7.3.6 or 7.3.7. | Accepted: the trigger needs a second dentry alias of a directory inode, and libfuse's high-level API gives one node ID per path, so stacfs does not reach it. Update the kernel when a stable release has the fix. | Operator of the host |

---

## 10. FUSE callbacks

The mount uses `ro=False` (D3).
`ro=True` would make the kernel refuse all writes before any callback runs, which would disable `mkdir` of query directories and written `filter.json` files.

| Callback | Behavior |
| -- | -- |
| `getattr` | Directories `S_IFDIR\|0o555`; files `S_IFREG\|0o444`; `filter.json` in a ready written-form query directory `S_IFREG\|0o644`; directories that can contain query directories (root, providers, collections, path-form and ready written-form query directories, views) `0o755`; symlinks `S_IFLNK\|0o777`. `st_ino` and `st_mtime` from §11. |
| `readdir` | Used for every directory. Returns all entries at once, every offset `0`: libfuse calls it once per `opendir` (and again on rewind) and serves the kernel's chunks from its own buffer, so one handle sees one consistent listing. A known entry carries its complete attributes, for `READDIRPLUS` (§11); any other entry carries its inode number only. |
| `access` | `0` for `F_OK`/`R_OK` on existing paths; `W_OK` only on the writable surface; else `EACCES`. |
| `open`, `read`, `release` | Handle registry. Data handles own an asset reader (§8); write handles own a buffer (§6.3). |
| `readlink` | Computed target (§4.3). |
| `mkdir`, `rmdir` | Query segments only (§6.2, §6.3); any other name `EROFS`. |
| `create`, `truncate`, `write`, `flush`, `unlink`, `utimens` | `filter.json` in a written-form query directory only (§6.3); elsewhere `EROFS`. |
| `rename`, `link`, `symlink`, `chmod`, `chown`, `mknod`, `setxattr`, `removexattr` | `EROFS`. |
| `statfs` | Synthetic read-mostly device: block size (`f_bsize`) 256 KiB, the read block; fragment size (`f_frsize`) 4096. |
| `destroy` | Close clients and caches. Removes the cache directory of the mount (§13). Not called on SIGKILL; the next mount removes the directory that such a mount left. |

Class flags: `use_ns = True`, `flag_nullpath_ok = True`, `use_readdir_plus = True` (D37).
After `open`, callbacks use `fh` and do not resolve the path again.

---

## 11. Kernel caching and inodes (D13)

- The mount loads libfuse 3 when it is installed, else libfuse 2 (D37).
  The vendored mfusepy tries libfuse 3 first; `FUSE_LIBRARY_NAME` or `FUSE_LIBRARY_PATH` overrides the choice.
  Only libfuse 3 offers `READDIRPLUS` and path invalidation.
- `use_ino=True`.
  `st_ino` is the first 63 bits of a BLAKE2b hash of the canonical path, with values below 1024 shifted up.
  Stable inodes keep `find` and other tree walkers consistent across symlinks.
- Mount options: `auto_cache`, `entry_timeout=10`, `attr_timeout=10`, `negative_timeout=1`.
  `auto_cache` keeps the page cache across opens while `st_mtime` and `st_size` are unchanged.
- `st_mtime` of a file is the time its content was produced: object fetch or result-set execution.
- Consequence: a changed `status.json` can appear stale for up to `attr_timeout` seconds.
- Below a written-form query directory, `st_mtime` is the latest registration or commit stamp of the directories on the path, if it is later.
  The stamps increase strictly, also within one clock tick.
  Without them, a rewrite to a body with a result of the same size (`limit` 3 to 4) kept the old `status.json` in the page cache with no time bound (observed 2026-12-05).
- After a commit of `filter.json` (§6.3), the mount drops what the kernel holds of the changed paths through `fuse_invalidate_path` (libfuse 3, D37).
  The changed paths are each registered directory at or below the written one, and its result files.
  The written `filter.json` itself is left out: its request is still running, and the kernel can hold its pages locked.
  Without this, a `stat` between two writes kept the old size and `st_mtime` of `status.json` for up to `attr_timeout`, and `cat` returned the old bytes (observed 2026-12-05; `tests/mount_test.py`).
  Residual: item folders and pages below the directory keep old attributes for up to `attr_timeout`; their content does not change.
  Residual: a result set that runs again after `result_ttl_seconds` gets no invalidation; the stamp rule bounds staleness by `attr_timeout`.
  Residual: under libfuse 2 the call is absent, and only the stamps apply.
- The option values are starting points; §19 calibrates them.
  P2.6 verifies that mfusepy passes them to libfuse.

### 11.1 Attributes with listings (`READDIRPLUS`)

The kernel asks for `READDIRPLUS` by default.
A reply entry with attributes creates the dentry and caches its attributes for `entry_timeout` and `attr_timeout`, so a following `stat` needs no `LOOKUP`.
An entry without attributes costs one `LOOKUP` and one `getattr` when it is examined.

- **Plus rule.** The vendored binding (D37) sends an entry with attributes exactly when its attribute dict holds `st_nlink`, that is, when it is the complete `getattr` result.
  A dict with only `st_mode` and `st_ino` gives the entry type (`d_type`) and nothing more.
  Every entry without attributes carries its type, so `ls` and `scandir` need no `stat` to tell files from directories.
  Directory attributes never need a request, so such an entry is a regular file, or a written query directory, whose name the listing knows.
  The binding sends attributes only with libfuse 3.17.1 or newer: in older libfuse 3 releases, offset-0 mode loses them (libfuse PR #896) or sends wrong entries (fixed by PR #1088).
- **Exact.** An entry sent with attributes must equal what `getattr` returns for that path at that time.
  A wrong `st_size` would stay in the kernel for `attr_timeout`, and with `auto_cache` a wrong `st_mtime` or `st_size` also drops the page cache.
- **No I/O.** Each directory node offers `known()`: the children whose attributes it can give without a request (no document fetch, `HEAD`, range read, or search).
  Its keys are a subset of the listed names.
  A child that would need I/O is sent without attributes, and the kernel looks it up as before.
- **One snapshot.** A directory node computes its names and its known children from one cached computation, so a listing is consistent with itself.

| Directory | Sent with attributes | Sent without (looked up) |
| -- | -- | -- |
| Root, provider | Provider directories, `.stac/`, the provider's catalog files, collection directories | Registered written-form query directories; `.stac` files (`providers.json` can send requests) |
| Collection | Metadata files, `summaries/`, `assets/`, item directories, `@next`, `@page/` | — |
| Item | `item.json`, metadata files, `properties/`, `assets/`; data files whose size is declared (`file:size`) or already known | Data files of unknown size; listed assets without a usable `href` (they fail with `ENOENT`, a known defect) |
| Asset | Metadata files; `data.*` and `size` when the size is known; `access` when the read strategy is known | The others, until a lookup makes them known |
| Query directory, view, page directory | Item links and directories, `@next`, `@page/`, `filter.json`, `status.json`; the other result files once the result set holds the items that they show | Result files that would start or continue a search |

Measured on Earth Search, `sentinel-2-l2a` with a warm object cache, before and after (median of 5 runs, 11 s apart, so path components are looked up again):

| Workload | `LOOKUP` before → after | Time before → after |
| -- | -- | -- |
| `ls -l` of the collection | 119 → 3 | 1024 ms → 57 ms |
| `find -ls` of one item | 595 → 7 | 6551 ms → 1066 ms |
| `du -s` of one item | 595 → 7 | 6448 ms → 1063 ms |
| `cp -r` of `properties/` | 4 → 4 | 881 ms → 465 ms |

The kernel still sends `GETATTR` for a node after a `readlink`, `read`, or `readdir` of it, because these mark its atime stale and `statx` asks for atime; only a read-only mount avoids this, and the mount is not read-only (D3).

---

## 12. Errors

| Situation | errno |
| -- | -- |
| Path outside the grammar, unknown object, malformed path query | `ENOENT` |
| `readdir` on a file | `ENOTDIR` |
| `read` on a directory | `EISDIR` |
| Mutation outside the query surface (§10) | `EROFS` |
| Invalid JSON in `filter.json` at `flush` | `EINVAL` |
| `filter.json` larger than 1 MiB | `EFBIG` |
| `mkdir` of an existing name, including any path-form query directory | `EEXIST` |
| `mkdir` of a query directory above `max_query_dirs` | `ENOSPC` |
| Backend 401/403, URL refused by policy, or a non-data response (D22: login page, bot challenge) | `EACCES` |
| Backend 404 | `ENOENT` |
| Backend 5xx or timeout after retries; result set in `error` state; size unknowable | `EIO` |
| Unexpected exception | `EIO` (D15) |

A wrapper at the callback boundary converts domain errors to `FuseOSError` and logs unexpected exceptions with their traceback.
Without it, mfusepy returns `EINVAL` for any uncaught exception (`mfusepy._wrapper`), which hides backend failures.

An errno carries no reason.
Result sets report reasons in `status.json` (D11).
**Error logs (D12).** One `ErrorLog` per mount keeps each error as one JSON line, in memory, oldest first.
Each line has `time` (UTC), `provider` (or `null`), `path`, `errno` (its symbolic name, or `null` for a note that failed no operation), and `message`.
`/.stac/log.jsonl` shows every error, the last 1,000,000 lines.
It also shows each line that the process logs at WARNING or above while the mount runs, such as a retry after a timeout: a note with `path`, `provider`, and `errno` `null`, kept whatever the log level.
The lines from before the mount log exists, such as a `.env` that other users can read, wait in memory and enter the log with their own times when the mount is built.
A detached mount without `--logfile` has no other place for these lines, and stacfs writes no log file that was not asked for.
`/{p}/status.jsonl` shows the errors of the provider `p`, the last 500 lines.
An error belongs to `p` when its path is below `/{p}/`, also after root query segments (`/?q=…/{p}/…`), or when the provider itself reports it (`/{p}`).
The two logs share each line object, so a provider error costs its memory once.
Before a line is kept, each URL in its path and message loses its user info and query values (`redact`, §8.6), so no log holds a credential, even when a caller passes a whole URL.
`status.jsonl` is always listed, and is empty while the provider has no errors.
A collection named `status.jsonl` is hidden, as one named `catalog.json` is.
The logs grow while the kernel keeps their old size for 10 s (§11), so `open` sets `direct_io` for them, and their reads skip the page cache.
Each log is a `Journal`: a list of lines with the absolute end offset of each line, so the log is appended to and never rebuilt.
Each `getattr` and `open` takes a `Snapshot`, which is only the start and end offsets, and each `read` joins only the lines of its range, found by binary search.
Dropped lines leave memory in batches of up to 1,024 lines; a read of a range that is already dropped returns no bytes.
Measured with 1,000,000 lines of about 250 bytes: about 300 MiB kept, 22 µs for a snapshot, and 250 µs for a 128 KiB read.
A provider root that stops resolving or answering after mount fails the operation that needs it with its errno (`EIO`, `EACCES`), and the reason goes to this file (§3.1).

**Live counts.** `/.stac/stats.json` shows what the mount sent and read since it started, so an agent can see the cost of its own reads.
One `Tally` per mount holds the counts; `build` creates it and passes it to the guard, the transport, and the block cache.
The counts start at mount and never reset.

| Count | Where it is counted |
| -- | -- |
| `connections` per host | `Guard.connect_tcp`, after the address check |
| `requests`, `1xx` to `5xx`, `failed` per host | `Guarded.handle_request`: each request that httpx sends, so each redirect hop and each retry; `failed` is any error before the reply headers: a transport error, or a connection that the guard refuses |
| `received_bytes` per host | `Shut.read`: the HTTP bytes received, with headers; after `start_tls` the stream gives decrypted bytes, so TLS records and the handshake are not counted |
| `hits`, `fetched` | `cached()`: blocks that a read found, and blocks that reads fetched |
| `prefetched`, `prefetch_used` | The prefetch ledger: blocks stored by a background fetch, and those that a read then used |

- The file shows host names only, never paths, queries, or tokens.
- Host names come from catalog hrefs, which are untrusted, so at most 256 hosts are named; the others count together as `(other hosts)`.
- Requests that fsspec sends for a `Storage` credential (`storage` or `aws_profile`, §9.4) do not go through the guard and are not counted per host; their blocks are counted.
- Prefetched blocks that the cache evicts unread are not counted apart: the ledger finds them only lazily, at its next reservation, so such a count would lag.
  `prefetched` minus `prefetch_used` gives the unused read-ahead.
- The time spent in requests is not counted: the transport sees only the time to the reply headers, and a body is read later, by the caller.

---

## 13. Caching

| Cache | Key | Value | Bound |
| -- | -- | -- | -- |
| Object cache | `(provider, kind, id)` | Parsed STAC object, or its absence | TTL per kind: items `item_ttl_seconds` (3600), collections and catalog `meta_ttl_seconds` (300); LRU of 4096 objects per kind and provider |
| Projection cache | Identity of a cached object, its directory kind, and the names taken by data files | The projected files of the object (§7); the entry keeps the object, so the identity cannot be reused | 16 MiB of projected bytes per provider, LRU |
| Result-set cache | `(scope, query key)` | `ResultSet` | `result_ttl_seconds` (300), count-bounded LRU |
| Block cache | `(url, block index)` | 256 KiB block | `block_cache_bytes` (128 MiB) LRU |
| Size cache | `url` | Content length and range support, or the absence of the object (HTTP 404 or 410) | `item_ttl_seconds` (3600); another failure `failure_ttl_seconds` (60) |
| Spool | `url` | Full object on disk | `spool_bytes` total, LRU, under the cache directory of the mount |
| Zip member attributes | `(url, total size)` | Central directory of a zip (§8.7) | Catalog TTL |
| Zip cache | `(url, total size, member index)` | Extracted, checked member on disk | `max_zip_products` (3) zips, `zip_cache_bytes` (8 GiB), `zip_idle_seconds` (1800), LRU by zip, under the cache directory of the mount (§8.7) |
| Kernel page cache | — | File contents | §11 |

Each cache provides single-flight loading: concurrent misses for one key cause one fetch.
Caches are created by the CLI and injected into `StacFS`.
A persistent cache across mounts is deferred (§16).

**Cache directory (D35).** The disk caches live in the XDG cache directory, never in the working directory or the mount point:

- `cache_dir` is `$XDG_CACHE_HOME/stacfs`; when `XDG_CACHE_HOME` is unset, empty, or not an absolute path, it is `~/.cache/stacfs` (XDG Base Directory Specification).
  `--cache-dir` overrides it.
- stacfs creates `cache_dir` with mode `0700`.
  It refuses to mount when `cache_dir` is a symlink, is not a directory, is not owned by the user, or is inside the mount point.
- Each mount uses its own directory `{cache_dir}/mounts/{m}/`, created with a random name and mode `0700`, with the subdirectories `spool/` and `zips/`.
  So two mounts never share or remove each other's files.
- A mount holds an exclusive `flock` on `{cache_dir}/mounts/{m}/lock` while it runs, and removes its directory at unmount.
  At mount, stacfs removes every other mount directory whose lock it can take: a mount that ended without unmount (SIGKILL, crash) left it.

---

## 14. Backends (D17)

```python
type Doc = dict[str, object]


class Backend(Protocol):
    def root(self) -> Doc: ...
    def capabilities(self) -> Capabilities: ...
    def collections(self) -> tuple[Doc, ...]: ...
    def collection(self, cid: str) -> Doc | None: ...
    def item(self, cid: str, iid: str) -> Doc | None: ...
    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid: ...
```

`Page` holds the items, the next cursor (or `None`), the count with its kind, and notes for the error log.
`Invalid` means that the backend cannot evaluate the query.
A mapped provider is a `Detected` backend, which chooses the API or static backend from the root (§3.1).
A `Cached` backend in front of each provider holds the object cache (§13); the items of a search page fill it unless the query restricts `fields`, which includes slim pages (§5.4).
`Capabilities` lists: STAC API Core, item search, CQL2 filter (which includes `/queryables`), `query` extension, sort, fields, collection items endpoint.

**STAC API backend:**
reads conformance classes from the landing page, follows `next` links including method, body, and merge flags, and uses `POST /search` when item search is supported, else `GET /collections/{coll}/items`.
Paging follows the rules of §5.1 (D20).
The count comes from `numberMatched` or `context.matched` (§5.3); servers such as Planetary Computer send only `numberReturned`, so the count is `unknown`.
`GET /collections` is also paged by `next` links (Copernicus Data Space, NASA CMR, swisstopo), with the same rules, a cycle stop, and a page limit.
The landing page is requested without a trailing slash and, after a 404, with one (CDS serves it only at `…/v1/`).
`GET /collections/{coll}/items` answering 501 means the API has no item endpoints (CDS); such collections have no items.
A JSON response that is not a JSON object is an error that names the URL; an HTML body is named as an HTML page (Digital Earth Africa answers `/collections` with an HTML error page and status 200).

**Static backend:**
walks links lazily.
Collections are found breadth-first over child links at any depth, bounded by `static_scan_limit`, and listed flat (§3.1).
A static root can be a remote URL or a local file (§3.1); every document passes normalization (§9.3) before its links are followed.
Items of a collection come from its item links and the item links of its descendant catalogs.
Search uses the local evaluator (§5.4).

Backends are synchronous and share one `Fetcher`.
Asynchronous backends are deferred until profiling shows blocking.

pystac-client and rustac are not used for now (D19).
The backend logic will be replaced later; that replacement reopens the reuse question.

---

## 15. Concurrency

- libfuse calls callbacks from several threads, at most 10 at once (its default `max_threads`; 16 parallel readers on MPC reached 10 requests at once, 2026-12-06).
  Every shared structure (caches, registries, handle table, clients) is thread-safe.
- The mount asks the kernel for `PARALLEL_DIROPS` at init, so lookups and listings in one directory also run in parallel.
  Without it, the kernel sends one lookup at a time per directory: 64 parallel reads of `item.json` in one MPC collection took 3.1 s instead of 0.9 s.
  A kernel without the feature keeps the serial order.
  Operations that change a directory (`mkdir`, `create`, `unlink`, `rmdir`) still lock it in the kernel.
- Single-flight loading (§13) prevents duplicate fetches.
- Global queries use a bounded `ThreadPoolExecutor`.
- Sibling size requests (§8.3) use a bounded `ThreadPoolExecutor` with `max_connections_per_host` workers; unmount drops the waiting requests.
- Prefetch (§8.4) uses 4 background workers; unmount drops the waiting jobs.
- Unmount then closes the HTTP client, which shuts down each open socket before it closes it, so a running background request ends at once and does not wait for its timeout.
- Zip extraction uses one thread per zip with a running stream, at most `max_zip_products`; `read` callbacks wait on a per-member event (§8.7).
- The transport limits connections per host.
- `nothreads=True` is a debugging option only.

---

## 16. Deferred and removed

| Item | State | Reason |
| -- | -- | -- |
| Browse tiles `browse/{z}/{x}/{y}.png` | Removed (D16) | Needs an index of all items, which contradicts the lazy model. A server-side mosaic service can replace it. |
| Derived pixel products (previews, windows, statistics) | Deferred | Needs pixel decoding in the daemon. VRTs (§8.5) cover band stacking. |
| Pre-signed URLs or direct access | Not planned (D2) | Agent must not receive credentials. |
| Query directory registrations and written filters persisted across mounts | Deferred | In memory for now. |
| Item and ItemCollection documents as `--map` roots | Deferred | Catalog and Collection roots cover the request. |
| Persistent object cache | Deferred | Calibrate in-memory caches first. |
| stac-geoparquet backend | Deferred | Would make static search practical at scale. |
| Native link-graph view (`children/`, `parent`) | Deferred | Collections and items cover the primary use. |
| Facets from the aggregation extension | Deferred | Path queries cover selection. |
| Async backends | Deferred | §14. |

---

## 17. Implementation state

The code in `stacfs/` implements this design (rewrite of 2026-12-05).
The code of the previous design is replaced; an archive of it is kept outside the repository.
The increments of §20 are done, except where §20 says otherwise.

The previous modules map to these packages:

| Previous module | Package |
| -- | -- |
| `paths.py`, `nodes.py` | `paths/`, `nodes/` |
| `materialize.py` | `project/` |
| `cog.py` | `data/` |
| `config.py` | `config/` |
| `auth.py` | `auth/` |
| `fetch.py` | `net/` |
| `backends/` | `backends/`, `stac/` |
| `cli.py` | `cli/`, `fs/` |
| New | `names/`, `query/`, `results/`, `search/`, `providers/`, `assets/`, `vrt/`, `products/`, `zips/`, `cache/`, `disk/` |

### 17.1 Deviations from this document

The code differs from the text above in these points (checked 2026-12-05).
Each one is a candidate for a change of the code or of the text.

| Topic | This document | The code |
| -- | -- | -- |
| `st_mtime` (§11, §5) | The time the content was produced: object fetch or result-set execution. | The mount start time for every entry; below a written-form query directory, the later registration or commit stamp (§11). |
| Local evaluation (§5.4) | A static catalog evaluates every filter locally over a scan of at most `static_scan_limit` items. | A static catalog evaluates only `collections` and `ids`; for another filter, its part of the result fails with the reason in `status.json` (state `error`, or `partial` when other providers answer). |
| Zip idle time (§8.7) | A zip without a lookup, `open`, or `read` for `zip_idle_seconds` is dropped. | Only `open` and `read` count as use. Idle zips are dropped when a zip is opened, not by a timer. |
| Zip member attributes (§8.7) | The cache holds the modification time of each member. | The modification time is not kept; members have the `st_mtime` of the mount. |
| Zip stream failure (§8.7) | After a failure, the stream restarts at the first member that is not complete. | The new stream starts at the latest requested member that is not complete; without one, at the first member that is not complete at or after the position of the failed stream, then from the start of the zip. After `retries + 1` failed streams in a row, the waiting reads fail with `EIO`. |
| Zip cache lock (§8.7, §15) | — | One lock guards the zip cache of the mount and the state of every zip. Extraction runs outside the lock. |
| Overlapping zip members (§8.7) | — | A stream takes only members at or after its position, so members whose bytes overlap an earlier member get their own stream. The zip cache limits bound the disk use. |
| Hidden zip members (§8.7) | The error log names the item. | The log line has the path `{item}/product.zip` and the count of hidden members, never their names. |

### 17.2 Verification limits

- `queryables.json` (§6) is tested against fake servers only.
- The CDSE `$value` download with the bearer token, and a Nodes listing without a token (D32), have no automated test; the product tree was observed against the live service.
- The CDSE product tree uses its own fetcher without credentials; its per-host concurrency limit is counted apart from the main fetcher.
- A data object that answers 404 or 410 stays absent for the size lifetime (`item_ttl_seconds`, default 3600 s); another size failure is kept for `failure_ttl_seconds` (default 60 s).
- The zip cache concurrency (§8.7) is model-checked in `docs/tla/ZipCache.tla` with small bounds: 2 or 3 readers, 2 zips, 1 or 2 members.
  Idle drops are covered only by random simulation.
  The model found two defects, now fixed: a byte reservation leak when a `.part` file cannot be created, and a lost wakeup when an open drops an idle zip.
- The NBS zip directory was checked against the live service once (2026-12-05): the central directory of an 844 MB product (95 files) loaded in 0.15 s, and the smallest member read byte-exact.

---

## 18. Changes to the original specification

The original specification, `stacfs.md`, is not in the repository; README.md states the motivation.
The section numbers below refer to it.
These parts are superseded:

| Original specification | Replaced by |
| -- | -- |
| §3 layout: `.catalog/`, `page_N/`, `.pagination/`, `browse/`, hand-picked files | §3, §7 |
| §3 and §7 symlink targets `../../../items/page_X/…`, `../../collections/…`, `../../{catalog}/…` (two of the three are wrong by one level) | §4.3 computed targets |
| §3 and §10.1 `{catalog}__{item_id}` naming | §4.3 hierarchical `{provider}/{coll}/{id}` |
| §3 `collections/`, `items/`, and `search/{name}/` directories | §3, §6 (D24, D25) |
| §4 per-catalog `auth`; `read_only`; `follow_next_automatically` | §9.2 credentials list; options removed |
| §5 "search is the core operation" | §1: direct mapping is primary |
| §5 lifecycle and §7 `write`/`unlink` rules | §6.3 |
| §5 "items not reachable by page traversal return `ENOENT`" | §4.3 by-ID resolution |
| §6 `.warning` sibling files; full download into memory | §8.2 `access` file; disk spool |
| §8 "kernel page cache makes repeat reads free" | §11 (holds only with `auto_cache` and stable `st_mtime`) |
| §10.2 `:` → `__` mapping ("colons are not valid in filenames") | §4.2 (colons are valid on Linux) |
| §10.3 browse tiles | §16 |
| `.help` files in every directory | `/llms.txt` |

---

## 19. Testing

| Layer | Method | Workers |
| -- | -- | -- |
| Names | Round-trip `decode(encode(x)) == x` over generated strings; reserved-name and long-name cases | parallel |
| Paths | Grammar tables of §4.1: path → `Location` or `ENOENT`, with query segments at root, provider, and collection level, nested segments, both aliases, a query segment in `.stac/` or below an item (`ENOENT`), and every precedence row of §4.2 | parallel |
| Queries | Path form and written `filter.json` canonicalize to the same key; constraint order invariance; `?q=A&B` and `?q=A/?q=B` give the same key; `?q=` and `?search=` give the same key; a name does not change the key; the name/property rule (`?q=eo:cloud_cover@lt=20` versus `?q=:eo:cloud_cover@lt=20`); value typing | parallel |
| Inheritance | Each row of §6.5: intersection of bbox, datetime, collections, ids; disjoint → empty, not error; smallest limit; second `sortby` → `ENOENT`; provider view lists collections by extent only (D28) | parallel |
| Providers | `--map` repeated; duplicate names and a clash with an enabled built-in stop the mount; `--no-provider-mpc` removes it; kind detection for API, Catalog, and Collection roots and an unsupported root (`EIO` with reason); duplicate collection IDs in a static tree (first in BFS order wins) | parallel |
| Normalization (D26) | Fixture documents: relative hrefs resolved against the document URL and not against `self`; `file:` hrefs, absolute paths, and relative hrefs in a local root removed and logged; no local read other than the mapped root file | parallel |
| Asset names (D27) | Default `{key}.{ext}`; key already ending in `.{ext}`; rename rules in order; a missing template field skips the rule; `{x.y}` and `{x[0]}` refused at config load; name collision → no item-level file, both `assets/{key}/data.{ext}` readable | parallel |
| Result sets | Mock backend with cursor pages: lazy execution, limit, count kinds, TTL, partial state, merge order | parallel |
| Symlinks | For every scope and query depth: `posixpath.normpath(join(dirname(link), target))` equals the canonical path | parallel |
| Projection | Fixture objects → expected entries; reserved-name collisions; redaction | parallel |
| Assets | Mock range server: byte-exact reads, 200-instead-of-206 → spool, size order, single-flight | parallel |
| Response validation (regression, D22) | Fake servers for each row of §19.1: 206 with wrong offset, missing `Content-Range`, short or truncated body; 200 above the size limit, declared and undeclared; 416 without `Content-Range` → one request without Range, then spool; 416 with `bytes */{size}` → error; cross-origin redirect to an HTML login page; same-origin HTML accepted as data; 202 bot challenge; zero-length and negative ranges | parallel |
| Retries (regression) | 429 with `Retry-After` in seconds, as a past date, and above the limit, waits 1 s past the stated time; 429 on the SAS token request retried; exponential backoff; last status reported after the final attempt; no retry for 400, 401, 403, 404, 409, 501; connection errors retried | parallel |
| Anonymous S3 (regression) | Fake S3: region probed once per bucket; regional virtual-host URL; path style for dotted buckets; key encoded exactly once; configured credentials sign with their own region; invalid bucket names, ports, user info, empty keys, and malformed region headers refused before any request | parallel |
| Provider API quirks (regression) | Collections paged by `next`, foreign `next` and cycles stop; landing 404 retried with slash; items 501 → empty; HTML or non-object JSON → named error | parallel |
| VRT | Generated VRT opens in GDAL; pixel equality against direct reads of a local fixture COG | parallel |
| Policy and credentials | Catalog href to `file:///etc/passwd` from an HTTP catalog or a local root → refused; `169.254.169.254` → refused; credential absent on other origins and on cross-origin redirects; redaction in `config.json`, hrefs, logs | parallel |
| Paging (regression, every backend) | Mock server whose pages differ and that ignores `page=`: page 1 differs from page 0; no request contains `page=`; relative `next` resolved; end of links → end of result set; cross-origin, scheme-downgrade, and protocol-relative `next` links not followed; cycle stops; concurrent readers get the correct pages | parallel |
| Page directories (D31) | Mock cursor server with and without `numberMatched`: `@page/0001` equals the directory listing; `@next` and `@prev` targets with 4-digit names; page `n` after page `n-1` costs one request; a jump above `max_page_walk` → `EIO`, a repeat continues; after the last page → `ENOENT`; `1`, `01`, `00001`, and `0000` → `ENOENT`; page 9999 with a `next` link → no `@next`, state `partial`; listing by rule 1 (exact count, server-capped page size, `limit`) and rule 2 (unknown or estimated count, more than `max_listed_pages`); empty page with `next` ends; expiry restarts on page access; symlink targets from root, provider, and collection query scopes; item ID `@page` encoded to `%40page` | parallel |
| Token credentials (regression) | Fake token endpoint: blob URL signed, existing query kept, token reused per container and refreshed before expiry, subscription key only on the token request, look-alike hosts (`….blob.core.windows.net.evil.example`), `http`, invalid container names, and already-signed URLs not signed; malformed token response → error; no `sig` in exception text | parallel |
| CDSE login (D30) | Fake identity server and download host: source precedence (CLI over environment over `.env.local` over `.env`, per value); only one value → mount error naming it; `.env` never sourced, other names not exported; refresh before expiry, password grant after refresh expiry; `invalid_grant` disables the login without a retry; 401 on data → one new token and one retry; bearer only on the download origin, not on a redirect to another origin; sentinel username, password, and tokens never in captured logs, exceptions, served files, or cache keys | parallel |
| CDSE on-demand zips (D36) | Without `--cdse-zip`: `assets/Product/`, `Product.zip`, and `assets/Product/data.zip` are not listed and give `ENOENT`, `Product/` still listed, `item.json` unchanged; with `--cdse-zip`: both listed and the zip spools; a `Nodes(…)/$value` href is not an on-demand zip | parallel |
| CDSE product tree (D32) | With `--cdse-zip`, fake OData `Nodes` server: `Product/` listed and `Product.zip` not listed when the `Product` href has the accepted form; any other href form (other origin, `http`, no UUID, extra path) → no tree and `Product.zip` listed; one listing request per directory, none before lookup; entries with `ChildrenNumber` 0 are files with size `ContentLength`; node names outside the name pattern skipped and logged; names never decoded into a request path from the agent's input alone (lookup of an unlisted name → `ENOENT`); listing failure → `EIO` naming `assets/Product/data.zip`; file reads go to `…/$value` with ranges and the bearer token only on the download origin; listing requests carry no token | parallel |
| NBS collection names (D33) | Fake NBS collections: unique valid titles become directory names; duplicate titles and titles outside the pattern keep the encoded ID and are logged; server requests use the ID; `collections=` accepts title and ID; path lookup by ID → `ENOENT` when a title is used | parallel |
| NBS zip directories (D34) | Local fixture zips (deflated and stored members, names with `..`, empty and other components) behind a mock range server: listing the item directory sends no request; the first listing inside `product.zip/` reads the central directory once, later listings, lookups, and `stat` send none; invalid member paths not listed and logged; listing order equals zip order; `open` starts one stream of consecutive ranges of at most 16 MiB, the opened member is served only after its CRC-32 check, and the other members follow in the order of §8.7 without more requests; deflated and stored members byte-exact; CRC mismatch, size mismatch, output above the declared size, unknown method, and encrypted member → `EIO` for that member only; `open` within `zip_jump_bytes` waits, beyond it starts a new stream; stream failure restarts at the first incomplete member; a fourth zip drops the least recently used one; `zip_cache_bytes` reached → background stops, a requested member evicts, a member above the limit → `EIO`; idle expiry; a member held by a file handle survives eviction until `release`; another total size reloads the central directory; every request passes through the `fetch.py` mock; unreadable central directory → `EIO` naming `assets/{key}/data.zip` | parallel |
| Cache directory (D35) | `XDG_CACHE_HOME` set, unset, empty, and relative → `$XDG_CACHE_HOME/stacfs` or `~/.cache/stacfs`; `--cache-dir` wins; directories created with mode `0700`; `cache_dir` as a symlink, a file, owned by another user, or inside the mount point → mount refused; two mounts get separate directories; a directory with a free lock is removed at mount, one with a held lock is kept; unmount removes the mount directory | parallel |
| CDSE live | With `CDSE_USERNAME` and `CDSE_PASSWORD` from `.env`: login, one ranged read of an OData `$value` (206, matching `Content-Range`, JPEG 2000 signature); one `Product/` listing without token; marked `live` | single worker |
| `StacFS` callbacks | Direct calls without a mount | parallel |
| Mount | Real mount: `ls`, `cat`, `readlink`, `mkdir` of a query directory lists it with the typed alias, `echo … > filter.json` twice, Python write, rename refused, `find -L` over a result set; quoted query paths from bash and zsh | single worker |
| Real catalogs | Every provider of §19.1: landing or collection JSON, at most two pages of two items (page 1 ≠ page 0), one range read of at most 16 bytes checked against the TIFF or Parquet magic; credential-protected providers must fail with a clear error. `tests/test_live_providers.py`, marked `live`, skipped unless `--live` | single worker (`-n 0`) |
| Measurement | Window read through the mount compared with GDAL direct access on a public COG, repeated runs; calibrates block size and timeouts | single worker |

The VRT tests use GDAL through rasterio.
Generated-input tests use `hypothesis`.
Both are approved (D18); each needs a registry check before it is added.

### 19.1 Provider matrix

Observed on 2026-12-05 with small live requests.
"Range" is the answer to `Range: bytes=0-15` on a data asset.
Re-check a row when its live test fails; providers change.

| Provider | Kind | Assets | Range | Notes |
| -- | -- | -- | -- | -- |
| Planetary Computer | API | Azure blob, SAS token (D21) | 206 | `next` links only; no `numberMatched` |
| Earth Search (Element 84) | API | HTTPS (S3 public) | 206 | `naip` (`s3://naip-analytic`) and `landsat-c2-l2` (`s3://usgs-landsat`) answer 403: requester-pays |
| Brazil Data Cube (INPE) | API | HTTPS | 206 |  |
| CanElevation | API | HTTPS | 206 | Single assets above 100 GB: a full download is never an option |
| swisstopo, MeteoSwiss | API (shared) | HTTPS | 206 | No `Accept-Ranges` header; collections paged |
| Digital Earth Africa | API | `s3://` in `af-south-1` | 206 | `/collections` answers an HTML error page with 200; items redirect to search |
| Digital Earth Australia | API | HTTPS, `s3://` | 206 | Web firewall can answer 202 with an empty body (bot challenge) |
| CDS / ECMWF | API, collections only | none | n/a | Landing page only with trailing slash; items 501 |
| Overture Maps | static | HTTPS Parquet | 206 | Collections nested two levels below the root |
| LINES (NZ elevation) | static | relative hrefs on S3 HTTPS | 206 | Hundreds of collections below the root |
| USGS LandsatLook | API | HTTPS needs login; `s3://usgs-landsat` is requester-pays | login redirect | Unauthenticated HTTPS reads end at an HTML login page (D22) |
| NASA CMR-STAC | API | HTTPS needs Earthdata Login | 401 | Collections paged |
| Copernicus Data Space (ESA) | API | `s3://eodata` on CDSE S3; HTTPS OData alternate needs an OIDC token | S3 403 `InvalidAccessKeyId`, OData 401 without credentials; OData 206 with a login token | 429 under load; collections paged (443); S3 endpoint is not AWS (§9.6) |
| NASA MAAP | API | `s3://nasa-maap-data-store` (public); some hrefs on other hosts | 206 | Some assets answer 404 |
| USGS Astrogeology | API | HTTPS on public S3 | 206 | Planetary bodies (Moon, Mars, …); coordinates are not on Earth. Not built in: no extraterrestrial sources (D29) |
| MET Norway NBS | API | HTTPS zip (SAFE) and netCDF on `nbstds.met.no`; OPeNDAP | 206 for zip and netCDF, without login or redirect; 400 for OPeNDAP | Collection IDs are UUIDs; titles are product types (`S2A-MSI-L2A`, D33). A suffix range (`bytes=-65536`) answers 400; closed ranges answer 206 |
| NASA VEDA | API | `s3://veda-data-store` | 403 (regional endpoint) | Not free for byte reads; rendered tiles only |

Copernicus Data Space limits each user to 4 connections and 20 MB/s.
With a login token, its OData `$value` answers 206 to range requests without a redirect (D30).
Measured on 2026-12-05 on one 7048503-byte `B04_10m` file: closed, open-ended (`bytes=N-`), and suffix (`bytes=-16`) ranges answer 206 with a correct `Content-Range`; a range past the end answers 416 with `bytes */7048503`; a 32-byte read at offset 500000 equals the same slice of a 1 MiB read.
Range support of its S3 service is not yet measured, because it needs S3 keys.

MET Norway NBS, measured on 2026-12-05 on one item from each of 13 collections (every ninth of 122, from Sentinel-1, -2, -3, and -5P): an anonymous 16-byte read answered 206 with `Content-Range` from `nbstds.met.no`, without a login or a redirect; the data are zip files and netCDF files (HDF5 signature).
The zip of one `S2A-MSI-L2A` product (903 442 735 bytes) has a central directory that closed ranges can read: 109 entries, all deflate-compressed, 68 of them JPEG 2000 files.
The current static backend lists only the root's direct children and does not cache documents, so Overture and LINES are covered only at fetch level until the static backend of §14 exists.

---

## 20. Build plan

Each increment lists its test, implementation sketch, and completion check.
The module names in the tables are those of the plan; §2 gives the packages that implement them.

State on 2026-12-05:

| Increments | State |
| -- | -- |
| P1.1–P1.6, P2.1–P2.5, P3.1–P3.4 | Done; automated tests pass. |
| P2.6 | Done. The kernel options are tested; the Planetary Computer check was run by hand. |
| P4.1 | Done without the GDAL check: GDAL is not installed here, so the tests parse the VRT XML and do not compare pixels. |
| P4.2 | Partly done. Root and provider scopes merge their parts; a static catalog evaluates only `collections` and `ids` and refuses other filters with a reason. A general local evaluator is not built. |
| P4.3 | Partly done. Caches, the transport, the result sets, and the zip cache have tests with threads; a stress test of a threaded mount is not built. |

### Phase 1 — Foundation

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P1.1 | `names.py` | Round-trip, reserved, long names | Percent-encoding plus hash suffix | All cases pass |
| P1.2 | `paths.py` | Grammar table | Pure parser to `Location` | Every row passes; no I/O |
| P1.3 | `config.py` | Credentials list, env substitution, redaction, provider entries and name check (§3.1) | Dataclasses | Redacted output contains no secret |
| P1.4 | `policy.py` | Policy cases (§19) | Scheme, host, and prefix matching | All policy cases pass |
| P1.5 | `fetch.py` | Ranged and full reads; policy applied on every call; no credential on other origins | Relay to fsspec (§9.4) | Policy tests pass through `fetch.py`; §9.4 checks 1–3 recorded |
| P1.6 | `cache.py` | TTL, LRU, single-flight under threads | Locks and per-key futures | Concurrent misses cause one load |

### Phase 2 — Direct mapping

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P2.1 | `backends/` | Mock API and static fixture: root, collections, item by ID, first page | `Backend` protocol | Both backends pass the same contract tests |
| P2.2 | `project.py` | Projection fixtures | Generic rule (§7) | Expected entries; hrefs redacted |
| P2.3 | `assets.py` | Range, spool, size; product tree with a fake `Nodes` server; zip directories with stream extraction over fixture zips | §8, §8.7 | Byte-exact against fixture; product-tree tests pass |
| P2.4 | `nodes.py` | `Location` → node with mock backends | Dispatch table | Children and bytes match fixtures |
| P2.5 | `filesystem.py` read callbacks | Direct calls | resolve → node → dispatch | `ls`/`cat` semantics without mount |
| P2.6 | `cli.py` mount | Real mount; check that kernel options reach libfuse | `ro=False`, `use_ino=True`, options, `--map`, provider flags | Planetary Computer: `ls /ms_planetary_computer`, `cat {coll}/{id}/properties/eo:cloud_cover`, rasterio window read on `{coll}/{id}/B04.tif` |

### Phase 3 — Queries

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P3.1 | `query.py` | Canonicalization, path parsing, item-search parsing | Immutable `Query` | Both forms produce equal keys |
| P3.2 | `resultset.py` and page directories | Mock cursor backend | §5, §5.6 | All result-set and page-directory tests pass |
| P3.3 | Query directories in `paths.py` and `nodes.py` | Query segments at root, provider, and collection level; nesting; inheritance (§6.5) | §6.2, §6.5 | Symlink and inheritance tests pass; `results.tsv` order matches server order |
| P3.4 | `search.py`, `mkdir`/`rmdir`, and write callbacks | Mount test with shell and Python writes | §6.2 listing, §6.3 | Registered directories listed with the typed alias; re-write works; invalid JSON reported in `status.json`; `ENOSPC` above `max_query_dirs` |

### Phase 4 — VRT, scale, hardening

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P4.1 | `vrt.py` | GDAL opens VRT; pixels equal direct reads | §8.5 | True-color VRT from Earth Search item reads through the mount |
| P4.2 | Global scope and local evaluator | Merge order, partial state, scan limit | §5.4, §5.5 | Tests pass |
| P4.3 | Hardening | Concurrency stress on a threaded mount; measurement (§19) | — | No errors under stress; option values recorded with measurements |

---

## 21. Open questions

| # | Question | Needed for | Next check |
| -- | -- | -- | -- |
| Q7 | Default values (limits, TTLs, timeouts, block size). | P4.3 | Measurement |

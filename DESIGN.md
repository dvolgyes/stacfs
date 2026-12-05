# stacfs — Design

> **Status:** Revised design, 2026-12-05.
> Not implemented.
> The code in `stacfs/` predates this revision and does not implement it (§17).
> Where this document and `stacfs.md` disagree, this document is authoritative (§18).

Decision states used in this document:

- **DECIDED** — the user made the decision.
- **ADOPTED** — the decision corrects a defect found in the 2026-12-05 design review, or follows directly from a DECIDED item.
- **OPEN** — evidence or a user decision is still missing.

---

## 0. Decision log

| ID | Decision | State | Section |
| -- | -- | -- | -- |
| D1 | Queries are accepted in two forms: encoded in the path (`q/key=value/...`) and as a written `query.json`. Both forms resolve to the same result set. | DECIDED | §6, [ADR-0001](docs/adr/0001-query-interface.md) |
| D2 | Asset data is read only through the mount. Generated VRT files reference mount paths. The agent never receives pre-signed URLs, `/vsicurl/` paths, or credentials. | DECIDED | §8 |
| D3 | Mount with `ro=False`. Every mutating callback returns `EROFS` except the named-query surface. | ADOPTED (required by D1) | §10 |
| D4 | One `ResultSet` abstraction for collection listings and all query scopes. Forward-only cursor pagination. No `page_N` directories. | ADOPTED (fixes random-access paging defect) | §5 |
| D5 | One canonical directory per item: `/{cat}/collections/{coll}/items/{id}/`. Result sets contain symlinks whose targets are computed, not written by hand. | ADOPTED (fixes broken symlink targets) | §4.3 |
| D6 | One reversible encoding for every name that comes from catalog data. | ADOPTED (fixes name collisions) | §4.2 |
| D7 | Credentials bind to URL prefixes, not to catalogs. | ADOPTED (security) | §9.2 |
| D8 | URLs taken from catalog JSON pass a scheme and host policy before any fetch. | ADOPTED (security) | §9.3 |
| D9 | Query-parameter values in every served `href` are redacted. | ADOPTED (follows D2) | §8.6 |
| D10 | STAC objects are projected into directories by one generic rule instead of hand-picked file lists. | DECIDED | §7 |
| D11 | Every result set exposes `status.json`. | ADOPTED (required by D1: `release` cannot report errors) | §5.2 |
| D12 | A mount-wide error log at `/.stac/errors.log`. | DECIDED | §12 |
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

---

## 1. Purpose and scope

stacfs mounts one or more STAC catalogs as a POSIX directory tree for AI agents.
It supports dynamic STAC APIs and static STAC catalogs.
The agent reads small text files to discover and select data, and reads pixels through the mount.
The agent never handles credentials.

**Primary use:** direct mapping.
The agent goes from catalog to collection to item to asset, and reads pixel windows with GDAL or rasterio on mount paths.
This path needs no query state.

**Secondary use:** queries.
The agent selects items by space, time, and properties through path-encoded queries or `query.json` (D1).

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

1. `paths.py` parses a path into a typed `Location`.
   Parsing is pure and performs no I/O.
2. `nodes.py` maps a `Location` to a node that lists children and produces bytes lazily.
3. `filesystem.py` implements the FUSE callbacks as resolve → node → dispatch.

```mermaid
graph TD
    cli[cli.py: mount boundary, mfusepy] --> fs[filesystem.py: callbacks]
    fs --> paths[paths.py: path to Location]
    fs --> nodes[nodes.py: Location to node]
    paths --> names[names.py: name encoding]
    paths --> query[query.py: query model]
    nodes --> project[project.py: JSON projection]
    nodes --> rs[resultset.py: result sets]
    nodes --> search[search.py: named queries]
    nodes --> assets[assets.py: data proxy]
    nodes --> vrt[vrt.py: VRT generation]
    rs --> query
    rs --> backends[backends/: API and static]
    search --> query
    backends --> fetch[fetch.py: transport]
    assets --> fetch
    fetch --> policy[policy.py: URL policy and credentials]
    policy --> auth[auth.py: credential providers]
    config[config.py] -.injected.-> cli
    cache[cache.py] -.injected.-> nodes
```

Dependency rules:

- Only `cli.py` imports mfusepy.
  `StacFS` in `filesystem.py` is testable by direct calls without a mount.
- `fetch.py` enforces `policy.py` on every request.
  No other module performs network or file I/O for catalog-derived URLs.
- All state (caches, registries, clients) is injected into `StacFS`.
  No module-level mutable state.

---

## 3. Namespace

```
/
├── .stac/
│   ├── config.json            resolved config, secrets redacted (§9.5)
│   ├── catalogs.json          catalogs and connection status
│   ├── help.md                path grammar, query keys, write rules
│   └── errors.log             last N errors (D12)
├── q/...                      global path query, all catalogs (§6.2)
├── search/{name}/             global named query (§6.3)
└── {cat}/
    ├── catalog.json           root catalog object
    ├── conformance.txt        API only: one conformance class per line
    ├── queryables.json        API only, when the server offers it
    ├── collections/
    │   └── {coll}/
    │       ├── collection.json         full object; projection files (§7)
    │       ├── summaries/{key}
    │       ├── queryables.json         API only, when offered
    │       ├── items/
    │       │   └── {id}/               canonical item directory (§4.3)
    │       │       ├── item.json       full object; projection files (§7)
    │       │       ├── properties/{key}
    │       │       ├── assets/{key}/
    │       │       │   ├── asset.json
    │       │       │   ├── href        redacted (§8.6)
    │       │       │   ├── type
    │       │       │   ├── roles.json
    │       │       │   ├── size        bytes, when known
    │       │       │   ├── access      range | spool, with notes (§8.2)
    │       │       │   └── data.{ext}  byte-exact proxy (§8.1)
    │       │       └── vrt/
    │       │           ├── true_color.vrt
    │       │           └── {k1}+{k2}+....vrt   resolvable, not listed (§8.5)
    │       ├── q/...                   collection path query
    │       └── search/{name}/          collection named query
    ├── q/...                           catalog path query
    └── search/{name}/                  catalog named query
```

Removed relative to `stacfs.md`:
`.catalog/` (its files move to `{cat}/`), `items/page_N/`, `items/.pagination/`, `browse/` (D16), `.warning` sibling files (replaced by `access`), and `search_schema.json` (§6.4).

---

## 4. Paths

### 4.1 Grammar

| Path | Location |
| -- | -- |
| `/` | `Root` |
| `/.stac/{file}` | `MetaFile(file)` |
| `/{cat}` | `CatalogRoot(cat)` |
| `/{cat}/{catalog.json,conformance.txt,queryables.json}` | `CatalogFile(cat, file)` |
| `/{cat}/collections` | `CollectionsDir(cat)` |
| `/{cat}/collections/{coll}` | `CollectionDir(cat, coll)` |
| `/{cat}/collections/{coll}/{file}` | `ObjectFile(collection, path)` |
| `/{cat}/collections/{coll}/items` | `ItemsDir(cat, coll)` |
| `/{cat}/collections/{coll}/items/{id}/...` | `ItemDir` / `ObjectFile(item, path)` / `AssetDir` / `AssetFile` / `VrtFile` |
| `{scope}/q/{seg}/.../{seg}` | `QueryDir(scope, segments)` |
| `{scope}/q/{seg}/.../{file}` | `ResultFile(scope, segments, file)` |
| `{scope}/q/{seg}/.../items/...` | `ResultLink(scope, segments, ref)` |
| `{scope}/search` | `SearchRoot(scope)` |
| `{scope}/search/{name}` | `NamedQueryDir(scope, name)` |
| `{scope}/search/{name}/{file}` | `NamedQueryFile(scope, name, file)` |
| `{scope}/search/{name}/items/...` | `ResultLink(scope, named=name, ref)` |

`{scope}` is `/` (global), `/{cat}` (catalog), or `/{cat}/collections/{coll}` (collection).
Any path that does not match the grammar resolves to `ENOENT`.
Existence of the referenced objects is checked by the node layer, not by the parser.

### 4.2 Name encoding (D6)

Collection IDs, item IDs, asset keys, property keys, and summary keys come from untrusted catalog data.
One function pair, `encode(name)` and `decode(name)` in `names.py`, converts them to file names and back.

`encode` percent-encodes these characters and keeps all other characters:

- `%` (the escape character itself),
- `/` and NUL (invalid in POSIX names),
- a leading `.` (prevents `.`, `..`, and hidden names).

Colons are valid in Linux file names, so `eo:cloud_cover` stays `eo:cloud_cover`.
The earlier `:` → `__` mapping is dropped, because it cannot be reversed.

If an encoded name exceeds 255 bytes, `encode` returns its first 200 bytes, then `~`, then 16 hex digits of a SHA-256 hash of the full name.
`names.py` records the long name when it lists it.
A lookup of a hashed name that was never listed resolves to `ENOENT`.

Catalog names come from the trusted config.
`config.py` rejects catalog names that `encode` would change.

**Reserved names win.**
In a directory that mixes fixed entries and projected keys, a key that equals a fixed entry name is not projected; it stays readable in the full JSON file.

### 4.3 Canonical items and symlinks (D5)

Each item has exactly one canonical directory: `/{cat}/collections/{coll}/items/{id}/`.

A result set's `items/` directory contains symlinks to canonical directories.
Its layout follows the scope, because STAC item IDs are unique only within a collection:

| Scope | Link path inside the result set |
| -- | -- |
| collection | `items/{id}` |
| catalog | `items/{coll}/{id}` |
| global | `items/{cat}/{coll}/{id}` |

The symlink target is computed as `posixpath.relpath(canonical_dir, posixpath.dirname(link_path))`.
The depth varies with the number of query segments, so no target is written by hand.
Example: from `/{cat}/collections/{coll}/q/bbox=…/items/{id}` the target is `../../../items/{id}`.

The collection `items/` directory resolves any ID on lookup.
Its listing shows the first `browse_limit` items (default 100) of the collection's default result set (§5) in server order.
More items are reachable through `q/limit=N/`.

By-ID resolution:

- **STAC API:** `GET /collections/{coll}/items/{id}`.
- **Static STAC:** (1) the ID index filled during traversal, (2) the best-practice layout `{collection_dir}/{id}/{id}.json`, (3) a bounded traversal (`static_scan_limit`).
  If all three fail, the lookup resolves to `ENOENT` and the reason goes to the error log.

---

## 5. Result sets (D4)

### 5.1 Model

A `ResultSet` is identified by `(scope, canonical_query)` and is immutable for its lifetime.
It holds the pages fetched so far and the cursor to the next page.
A collection's `items/` listing is the result set of the empty query at collection scope.

Pagination is forward-only.
STAC API pages are reached through `next` links, including links that carry a POST body.
Static catalogs are reached through item and child links.
No page can be addressed by number.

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

`limit` bounds the number of items a result set exposes.
The default is `default_limit` (100); the maximum is `max_limit` (1000).

A result set is executed lazily, on the first read of `count.txt`, `context.json`, `results.tsv`, `results.geojson`, or `items/`.
Reading `query.json` or `status.json` does not execute it.

A result set is a snapshot.
After `result_ttl_seconds` (default 300), the next access executes it again.
The `st_mtime` of its files is the execution time.

### 5.2 Files in every result-set directory

| File | Content |
| -- | -- |
| `query.json` | In `q/` directories: the canonical query, read-only. In `search/{name}/`: the bytes the agent wrote. |
| `status.json` | `{"state": "pending" \| "ok" \| "partial" \| "error", "executed_at", "warnings": [], "error": {...} \| null, "request": {...}}`. Always readable. |
| `count.txt` | Matched count as an integer, or `unknown`. |
| `context.json` | `{"matched", "matched_kind": "exact" \| "estimate" \| "unknown", "returned", "limit"}` |
| `results.tsv` | Header row, then one row per item: `rank`, `catalog`, `collection`, `id`, `datetime`, then the columns in `tsv_columns` (default `eo:cloud_cover`, `platform`, `gsd`, `proj:code`). Empty cell when absent. |
| `results.geojson` | FeatureCollection of the exposed items, hrefs redacted (§8.6). |
| `items/` | Symlinks (§4.3). |

`results.tsv` carries the server's order.
`ls items/` sorts names, so it cannot show rank.

When the state is `error`, reads of `count.txt`, `context.json`, `results.*`, and `items/` fail with `EIO`.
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

### 5.5 Global scope

A global query runs once per catalog in a bounded thread pool.
With `sortby`, the per-catalog results are merged by sort key (k-way merge).
Without `sortby`, results are concatenated in config order.
`limit` applies to the total.
A catalog that fails makes the state `partial`; `status.json` lists the failure per catalog.
Results from different catalogs are not deduplicated.

---

## 6. Queries (D1)

### 6.1 Query model

`query.py` defines one immutable `Query`:

| Field | Meaning |
| -- | -- |
| `collections` | Collection IDs (catalog and global scope only). |
| `ids` | Item IDs. |
| `bbox` | 4 or 6 numbers. |
| `datetime` | Instant or interval; either end may be open. |
| `filters` | List of `(property, operator, value)`; operators `eq ne lt le gt ge in`. |
| `cql2` | CQL2 text, AND-combined with `filters`. |
| `sortby` | List of `(property, direction)`. |
| `limit` | Integer, `1 ≤ limit ≤ max_limit`. |
| `passthrough` | Item-search fields that the path form cannot express (`intersects`, `fields`, `query`), from `query.json` only. |

The canonical form has sorted keys, sorted `filters`, and normalized numbers.
The result-set key is the SHA-256 of the canonical JSON.
Two queries with the same canonical form share one result set.

### 6.2 Path form

Each segment below `q/` adds one constraint.
Segment order does not change the query.

| Segment | Meaning | Example |
| -- | -- | -- |
| `bbox=w,s,e,n` | Bounding box | `bbox=13.2,52.4,13.6,52.6` |
| `datetime=a..b` | Interval; `a..` and `..b` are open-ended; a single value is an instant | `datetime=2024-06-01..2024-08-31` |
| `collections=a,b` | Collections (catalog and global scope) | `collections=sentinel-2-l2a` |
| `ids=a,b` | Item IDs | `ids=S2A_…,S2B_…` |
| `{prop}@{op}={value}` | Property comparison | `eo:cloud_cover@lt=20` |
| `sortby=+p,-q` | Sort order | `sortby=+eo:cloud_cover` |
| `limit=N` | Result bound | `limit=10` |
| `filter={cql2-text}` | CQL2 text, percent-encoded | `filter=platform%3D%27sentinel-2a%27` |

Rules:

- Keys and values are percent-decoded.
  `/` inside a value must be written as `%2F`.
- A value is parsed as a JSON scalar when it is valid JSON; otherwise it is a string.
  `20` is a number, `true` is a boolean, `0042` and `sentinel-2a` are strings, `%220042%22` is the string `0042`.
- `@` separates property and operator, because `@` does not occur in STAC property names.
- Repeated `{prop}@{op}` segments are AND-combined.
  A repeated scalar key (`bbox`, `datetime`, `limit`, `sortby`) resolves to `ENOENT`.
- An unknown key or a malformed value resolves to `ENOENT`; the reason goes to the error log.
- Every query directory is a result-set directory (§5.2).
  `readdir` lists only the result-set files; refinements are resolvable but not listed.
- The read-only `query.json` in each query directory shows the canonical query.
  It is the bridge from the path form to the `query.json` form.

Example:

```bash
cd /mnt/stac/earth_search/collections/sentinel-2-l2a/q
cat bbox=13.2,52.4,13.6,52.6/datetime=2024-06-01..2024-08-31/eo:cloud_cover@lt=20/sortby=+eo:cloud_cover/limit=10/results.tsv
```

### 6.3 `query.json` form

Named queries live under `{scope}/search/{name}/`.
`search.py` keeps a registry of `name → written bytes` per scope; the result set comes from §5.

| Operation | Behavior |
| -- | -- |
| `mkdir search/{name}` | Creates an empty entry. `name` must be unchanged by `encode`. |
| `create`, `open(O_WRONLY\|O_TRUNC)`, `truncate(0)` on `query.json` | Allowed. Allocates a write buffer on the handle. |
| `write` | Writes into the handle's buffer at the given offset. |
| `flush` | Best effort: if the buffer is not valid JSON, returns `EINVAL`. |
| `release` | Commits the buffer: parses the STAC item-search body into a `Query`, stores the bytes. Errors go to `status.json`. |
| `read query.json` | Returns the bytes last committed. |
| `unlink query.json` | Clears the entry; the result-set files disappear. |
| `rmdir search/{name}` | Removes the entry, with or without a committed query. |
| `utimens query.json` | Accepted, no effect (`touch` works). |
| Any other create, `rename`, `link`, `symlink` | `EROFS`. |

Supported write commands: `cat > query.json`, `echo '…' > query.json`, `tee query.json`, Python `open(…, "w")`.
Editors that save through a temporary file and `rename` are not supported; `help.md` says so.

Many shells ignore errors from `close()`.
`status.json` is therefore the authoritative place for validation and execution errors.

The body uses STAC item-search syntax (`bbox`, `datetime` with `/`, `intersects`, `collections`, `ids`, `filter`, `filter-lang`, `query`, `sortby`, `limit`, `fields`).
Named queries are kept in memory and are lost at unmount.

### 6.4 Validation

`query.py` validates structure locally: types, `bbox` length, `datetime` syntax, `limit` range, and operator names.
The server validates semantics.
On a server error, `status.json` contains the HTTP status and the server's error body, with secrets redacted.

`/{cat}/queryables.json` and `/{cat}/collections/{coll}/queryables.json` show the server's queryables, when offered.
The earlier `search_schema.json` is removed: STAC APIs do not publish a JSON Schema for the search body, and the old design fetched it from the mount's own path.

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

Examples: `items/{id}/properties/eo:cloud_cover` contains `12.4`, `items/{id}/bbox.json` contains the bbox array, `collections/{coll}/description` contains the description text.

This rule replaces the hand-picked file lists of `stacfs.md` (`datetime.txt`, `bbox.geojson`, `keywords.txt`, `href.txt`, …).
STAC extensions appear without code changes.

The size of a projected file requires its object.
`getattr` on projected files therefore fetches the object once and serves it from the cache afterwards.

---

## 8. Asset data access (D2)

### 8.1 `data.{ext}`

`data.{ext}` is a byte-exact proxy of the remote object.
A FUSE `read(offset, size)` maps to a ranged read of the same bytes.
stacfs does not parse TIFF structure: GDAL issues its own reads for headers, IFDs, and tiles.

`ext` comes from the suffix of the href's URL path (query string ignored).
If there is no suffix, `ext` comes from the MIME map in `constants.py`, else `bin`.

### 8.2 Read strategy

The `access` file reports the strategy for the asset.

| Strategy | When | Behavior |
| -- | -- | -- |
| `range` | The server answers a Range request with 206 | Ranged reads through the block cache (§13). |
| `spool` | The server ignores Range (answers 200) | The object streams once into the disk spool; reads serve from the spool. Objects above `max_spool_bytes` (default 2 GiB) fail with `EIO`. |

`access` also notes when a TIFF asset is not marked cloud-optimized, because ranged reads then work but are inefficient.
Detection happens on the first read and is cached per URL.

Response validation (D22), on every read:

- Range requests send `Accept-Encoding: identity`, so offsets refer to the stored bytes.
- A 206 is accepted only when `Content-Range` is present and starts at the requested offset.
  The body must hold exactly `min(offset + length, total) - offset` bytes; a short body is an error, not a short read.
- A 200 to a Range request means the server ignores Range: the strategy becomes `spool`.
  When the declared length is above the limit (`max_spool_bytes`; current code: `max_full_bytes`, 256 MiB, held in memory), the read fails before the body is read.
  A body without a declared length stops at the limit.
- Any status other than 200, 203, or 206 is an error, also when the body is not empty (Digital Earth Australia answers a bot challenge with 202 and an empty body).
- A redirect to another origin that ends in `text/html` is an authentication page, not data (USGS LandsatLook redirects asset reads to a login page that answers 200).

All observed range-capable providers answer 206 also without `Accept-Ranges` (swisstopo), so range support is detected from the response, not from headers.

### 8.3 Size

`st_size` of `data.{ext}` comes from, in order:

1. the asset's `file:size`,
2. one cached HEAD request (single-flight per URL),
3. the spool, for objects without `Content-Length` and below `max_spool_bytes`.

If none succeeds, `getattr` fails with `EIO`.
stacfs never reports size 0 for a real object, because GDAL then treats the file as empty.

### 8.4 Read coalescing

Ranged reads are aligned to 64 KiB blocks and cached in the block cache.
Kernel readahead adds further coalescing.
Block size and cache size are calibrated by measurement (§19).

### 8.5 VRT files (D2, option 2)

`vrt/` provides GDAL VRT files whose sources are mount paths, not URLs.

- `vrt/true_color.vrt` is listed when the item has assets with the common names `red`, `green`, and `blue` (from `eo:bands` or STAC 1.1 `bands`).
- `vrt/{k1}+{k2}+….vrt` resolves for any combination of data assets, in the given band order.
  Asset keys are encoded (§4.2), and a `+` inside a key is written as `%2B`.

Each band is a `SimpleSource` with `<SourceFilename relativeToVRT="1">../assets/{key}/data.{ext}</SourceFilename>`.
GDAL opens the VRT, then reads every source through the mount.
No URL and no credential appears in a VRT.

The VRT grid comes from STAC metadata only:

- shape and geotransform from `proj:shape` and `proj:transform`,
- CRS from `proj:code`, `proj:epsg`, or `proj:wkt2`,
- data type and nodata from `raster:bands` or STAC 1.1 `bands`.

Assets with different resolutions share the finest grid; coarser sources are scaled through `SrcRect` and `DstRect`.
Assets with different CRS, or with missing metadata, make the VRT resolve to `ENOENT`, and the reason goes to the error log.
stacfs does not probe file headers to build VRTs in this version.

### 8.6 Href redaction (D9)

Every `href` served to the agent is redacted.
This covers the `href` file and every `href` field in served JSON (`links`, `assets`, `results.geojson`).

- Every query-parameter value is replaced by `REDACTED`; parameter names stay.
- User info (`user:password@`) is removed.

Fetches use the original href.
Redacted hrefs serve provenance only; the agent reads data through `data.{ext}` and `vrt/`.

### 8.7 Not provided

Pre-signed URLs, `/vsicurl/` paths, and credentials in the agent's environment are not provided (D2).
Adding them later is additive and would need a new decision.

---

## 9. Transport, credentials, and URL policy

### 9.1 Threat model

| Element | Trust | Notes |
| -- | -- | -- |
| Config file | Trusted | Written by the operator. May contain secrets and `auth_refresh_command`. |
| Catalog JSON (API responses, static files) | Untrusted | May reference any URL, contain any name, and contain text aimed at the agent. |
| Agent | Partly trusted | May be steered by catalog text (prompt injection). Must not obtain credentials. |
| Protected assets | — | Operator credentials, local files, internal network services. |

Requirements:

- R1: A credential is sent only to the URL prefix it is configured for.
- R2: A URL from catalog JSON cannot make stacfs read local files or internal services, unless the config allows it.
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

This replaces the per-catalog `auth` block of `stacfs.md`.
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
- `account` and `container` must be valid Azure names (account `[a-z0-9]{3,24}`, container 3–63 characters of `[a-z0-9-]`) before they are put into the token URL.
  A URL that fails this check is fetched unsigned.
- Tokens are cached per `(account, container)` and replaced `token_refresh_margin_seconds` (default 300) before `msft:expiry`.
  The cache is thread-safe; one token request per container is in flight at a time.
- The optional subscription key is sent only to the token endpoint, in the `Ocp-Apim-Subscription-Key` header.
  It is never sent to the STAC API or to blob storage.
- A URL that already has a `sig` query parameter is not signed again.
- A token response without `token`, without `msft:expiry`, or with an expiry without a time zone is an error, not an unsigned fallback.
- Signing happens inside `fetch.py`, immediately before the request.
  The signed URL is never stored in a cache key, a served file, `status.json`, an exception message, or a log line (R3, §9.5).

### 9.3 URL policy (D8)

`policy.py` checks every URL that comes from catalog JSON before `fetch.py` opens it.

- **Schemes:** `https`, `http`, and the object-store schemes the transport supports (`s3`, `az`, `gs`).
  `file` is allowed only when the catalog root is a `file` URL and the real path of the target lies under the real path of the catalog root directory.
- **Hosts:** after DNS resolution, loopback, link-local (including `169.254.169.254`), private, unique-local, multicast, and unspecified addresses are refused.
  Exceptions: hosts of configured catalog URLs, and hosts listed in `allow_private_hosts`.
  The check applies to the address actually connected, so DNS rebinding cannot bypass it.
- **Redirects:** at most 5; each hop passes the same policy.
- **Size:** JSON responses above `max_json_bytes` (default 64 MiB) are refused.

A refused URL fails the dependent operation with `EACCES`, and the reason goes to the error log.

### 9.4 Transport (D14)

`fetch.py` exposes one interface:

```python
class Fetcher(Protocol):
    def get(self, url: str, span: Span | None = None) -> bytes: ...
    def info(self, url: str) -> Info: ...
```

**fsspec is the default transport.**
`fetch.py` relays each call to fsspec with as little code as possible: `get` maps to `cat_file(url, start, end)`, `info` maps to `info(url)`.
stacfs does not implement request signing, credential chains, or retries that fsspec or its backend (s3fs, adlfs, gcsfs, the HTTP filesystem) already provide.
The custom S3 SigV4 and Azure SAS code of the current code base is removed.
Exception: token credentials (§9.2, D21).
Their tokens expire, so they cannot be fixed `storage_options`; `fetch.py` adds the current token to the URL before it relays the call.
This is the only URL signing stacfs owns.
The `planetary-computer` package also implements this signing; it is not yet evaluated as a dependency.

Each `credentials` entry (§9.2) becomes the `storage_options` of one fsspec filesystem instance.
`fetch.py` selects the instance by longest-prefix match, so a credential reaches only its prefix.
URLs with no match use an anonymous instance per protocol.

**Fallbacks, in this order:** obstore, then httpx2.
A fallback is used only for a case where fsspec is a bad match, and only after that case is shown by a test or measurement.
Each use of a fallback is recorded in this section with its reason.

Checks required before P1.5 is complete:

1. Confirm in the package registry that fsspec and the selected backends exist, are maintained, and are the intended packages.
2. Show that the URL policy (§9.3) applies to the address that is actually connected, including after redirects.
   For HTTP, the candidate mechanism is a custom resolver in the aiohttp connector passed through `client_kwargs`.
   If no mechanism works for a protocol, the DNS-rebinding gap is a residual risk for that protocol (§9.6).
3. Show that redirects to a different origin do not carry the instance's credentials.

Requirements on any transport, observed on real providers (§19.1):

- **Retries:** connection errors and HTTP 408, 429, 500, 502, 503, 504 are retried up to `max_retries` with exponential backoff.
  `Retry-After` (seconds or HTTP date) replaces the backoff; a value above `max_retry_after_seconds` (60) fails at once instead of blocking a FUSE call.
  Other statuses fail at once, with the status in the error (Copernicus Data Space answers 429 under load).
- **Anonymous S3:** an `s3://bucket/key` href without configured credentials is read over HTTPS from the bucket's own region.
  The region comes from the `x-amz-bucket-region` header of one HEAD request per bucket, cached for the mount (Digital Earth Africa uses the opt-in region `af-south-1`, where the global endpoint does not work).
  Bucket name and region are validated before they become part of a host name.
  A bucket with dots uses path-style URLs, because virtual-host TLS fails for it.

### 9.5 Secrets

- `${ENV_VAR}` substitution happens at config load.
- `/.stac/config.json` and logs redact auth fields, URL user info, and query-parameter values.
- Transport errors name the URL without its query and fragment, and the failure as an HTTP status or exception type.
  They do not chain the transport exception, because its text contains the full, possibly signed, URL.
- `auth_refresh_command` runs only from the trusted config; it is never derived from catalog data.

### 9.6 Residual risks

| Risk | Disposition | Owner |
| -- | -- | -- |
| Catalog text steers the agent (prompt injection). | Not preventable by a filesystem. Impact is limited by R3. | Operator of the agent |
| Secrets inside non-`href` JSON fields. | Not redacted. | Catalog provider; documented in `help.md` |
| Agent copies data out through its other tools. | Out of scope. | Operator of the agent |
| DNS rebinding, if a transport cannot check the connected address (§9.4 check 2). | Open until P1.5. | Project owner |
| An `s3://` href names a bucket of a non-AWS S3 service. Copernicus Data Space hrefs are `s3://eodata/…` on `eodata.dataspace.copernicus.eu`; an AWS bucket named `eodata` also exists and belongs to someone else. | Open. stacfs must take the endpoint from the asset's `storage:schemes` or from per-catalog configuration, and never read a non-AWS bucket from AWS. Today the read fails with 403. | Project owner |
| A custom auth header (not `Authorization`) follows a cross-origin redirect; httpx strips only `Authorization`. | Open in the current code; §9.4 check 3 covers it for the new transport. | Project owner |

---

## 10. FUSE callbacks

The mount uses `ro=False` (D3).
`ro=True` would make the kernel refuse all writes before any callback runs, which would disable `query.json`.

| Callback | Behavior |
| -- | -- |
| `getattr` | Directories `S_IFDIR\|0o555`; files `S_IFREG\|0o444`; `query.json` in a named query `S_IFREG\|0o644`; `search/` and `search/{name}/` directories `0o755`; symlinks `S_IFLNK\|0o777`. `st_ino` from §11. |
| `readdir_with_offset` | Used for every directory. Entries carry monotonic offsets; result-set listings stream as pages arrive. |
| `access` | `0` for `F_OK`/`R_OK` on existing paths; `W_OK` only on the writable surface; else `EACCES`. |
| `open`, `read`, `release` | Handle registry. Data handles own an asset reader (§8); write handles own a buffer (§6.3). |
| `readlink` | Computed target (§4.3). |
| `mkdir`, `rmdir`, `create`, `truncate`, `write`, `flush`, `unlink`, `utimens` | Named-query surface only (§6.3); elsewhere `EROFS`. |
| `rename`, `link`, `symlink`, `chmod`, `chown`, `mknod`, `setxattr`, `removexattr` | `EROFS`. |
| `statfs` | Synthetic read-mostly device, block size 4096. |
| `destroy` | Close clients and caches. Not called on SIGKILL; the spool directory is recreated at mount. |

Class flags: `use_ns = True`, `flag_nullpath_ok = True`.
After `open`, callbacks use `fh` and do not resolve the path again.

---

## 11. Kernel caching and inodes (D13)

- `use_ino=True`.
  `st_ino` is the first 63 bits of a BLAKE2b hash of the canonical path, with values below 1024 shifted up.
  Stable inodes keep `find` and other tree walkers consistent across symlinks.
- Mount options: `auto_cache`, `entry_timeout=10`, `attr_timeout=10`, `negative_timeout=1`.
  `auto_cache` keeps the page cache across opens while `st_mtime` and `st_size` are unchanged.
- `st_mtime` of a file is the time its content was produced: object fetch or result-set execution.
- Consequence: a changed `status.json` can appear stale for up to `attr_timeout` seconds.
- The option values are starting points; §19 calibrates them.
  P2.6 verifies that mfusepy passes them to libfuse.

---

## 12. Errors

| Situation | errno |
| -- | -- |
| Path outside the grammar, unknown object, malformed path query | `ENOENT` |
| `readdir` on a file | `ENOTDIR` |
| `read` on a directory | `EISDIR` |
| Mutation outside the named-query surface | `EROFS` |
| Invalid JSON in `query.json` at `flush` | `EINVAL` |
| Backend 401/403, URL refused by policy, or a non-data response (D22: login page, bot challenge) | `EACCES` |
| Backend 404 | `ENOENT` |
| Backend 5xx or timeout after retries; result set in `error` state; size unknowable | `EIO` |
| Unexpected exception | `EIO` (D15) |

A wrapper at the callback boundary converts domain errors to `FuseOSError` and logs unexpected exceptions with their traceback.
Without it, mfusepy returns `EINVAL` for any uncaught exception (`mfusepy._wrapper`), which hides backend failures.

An errno carries no reason.
Result sets report reasons in `status.json` (D11).
`/.stac/errors.log` (D12) keeps the last 100 errors with time, path, URL (redacted), HTTP status, and message.

---

## 13. Caching

| Cache | Key | Value | Bound |
| -- | -- | -- | -- |
| Object cache | `(catalog, kind, id)` | Parsed STAC object | TTL per kind: items `item_ttl_seconds` (3600), collections and catalog `meta_ttl_seconds` (300) |
| Result-set cache | `(scope, query key)` | `ResultSet` | `result_ttl_seconds` (300), count-bounded LRU |
| Block cache | `(url, block index)` | 64 KiB block | `block_cache_bytes` (128 MiB) LRU |
| Size cache | `url` | Content length and range support | Long TTL |
| Spool | `url` | Full object on disk | `spool_bytes` total, LRU, under `cache_dir` |
| Kernel page cache | — | File contents | §11 |

Each cache provides single-flight loading: concurrent misses for one key cause one fetch.
Caches are created by the CLI and injected into `StacFS`.
A persistent cache across mounts is deferred (§16).

---

## 14. Backends (D17)

```python
class Backend(Protocol):
    def root(self) -> dict[str, Any]: ...
    def capabilities(self) -> Capabilities: ...
    def collections(self) -> Iterator[dict[str, Any]]: ...
    def collection(self, cid: str) -> dict[str, Any] | None: ...
    def item(self, cid: str, iid: str) -> dict[str, Any] | None: ...
    def search(self, query: Query, cursor: Cursor | None) -> Page: ...
```

`Page` holds the items, the next cursor (or `None`), and the count with its kind.
`Capabilities` lists: item search, CQL2 filter, `query` extension, sort, fields, collection items endpoint, queryables.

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
Collections are found breadth-first over child links at any depth, bounded by `static_scan_limit`.
Items of a collection come from its item links and the item links of its descendant catalogs.
Search uses the local evaluator (§5.4).

Backends are synchronous and share one `Fetcher`.
Asynchronous backends are deferred until profiling shows blocking.

pystac-client and rustac are not used for now (D19).
The backend logic will be replaced later; that replacement reopens the reuse question.

---

## 15. Concurrency

- libfuse calls callbacks from several threads.
  Every shared structure (caches, registries, handle table, clients) is thread-safe.
- Single-flight loading (§13) prevents duplicate fetches.
- Global queries use a bounded `ThreadPoolExecutor`.
- The transport limits connections per host.
- `nothreads=True` is a debugging option only.

---

## 16. Deferred and removed

| Item | State | Reason |
| -- | -- | -- |
| Browse tiles `browse/{z}/{x}/{y}.png` | Removed (D16) | Needs an index of all items, which contradicts the lazy model. A server-side mosaic service can replace it. |
| Derived pixel products (previews, windows, statistics) | Deferred | Needs pixel decoding in the daemon. VRTs (§8.5) cover band stacking. |
| Pre-signed URLs or direct access | Not planned (D2) | Agent must not receive credentials. |
| Named queries persisted across mounts | Deferred | In memory for now. |
| Persistent object cache | Deferred | Calibrate in-memory caches first. |
| stac-geoparquet backend | Deferred | Would make static search practical at scale. |
| Native link-graph view (`children/`, `parent`) | Deferred | Collections and items cover the primary use. |
| Facets from the aggregation extension | Deferred | Path queries cover selection. |
| Async backends | Deferred | §14. |

---

## 17. Relation to the existing code

The code in `stacfs/` was written against the previous design.
It has not been reviewed against this revision.

Interim fixes in the current code (2026-12-05), kept until the rewrite:

- `backends/stac_api.py` follows `next` links for collection item pages and refuses cross-origin and non-GET links (D20).
  It still exposes `page_N` directories; page `N` is reached by walking `N` links from page 0.
- `auth.py` has the `planetary_computer` auth type, and `fetch.py` signs blob URLs with it (D21).
  It is still bound to a catalog, not to a URL prefix (D7), so `CogProxy` passes the catalog name.
- `fetch.py` errors no longer contain URL queries.

Expected impact, to be confirmed by a code audit:

| Module | Expected change |
| -- | -- |
| `paths.py`, `nodes.py` | Rewrite: new grammar (no `page_N`), query paths, named queries, computed symlinks. |
| `materialize.py` | Replaced by `project.py` (generic projection, href redaction). |
| `cog.py` | Becomes `assets.py`: add `spool` strategy, size order, single-flight. |
| `config.py`, `auth.py` | New `credentials` list mapped to fsspec `storage_options`; remove per-catalog `auth`, `read_only`, `follow_next_automatically`, `page_size`, and the custom SigV4 and SAS signing. |
| `fetch.py` | Thin relay to fsspec (D14); add `policy.py` enforcement. |
| `backends/` | New `Backend` protocol with cursor-based `search`. |
| `cli.py` | `ro=False`, `use_ino=True`, kernel cache options. |
| New | `names.py`, `query.py`, `resultset.py`, `search.py`, `project.py`, `vrt.py`, `policy.py`. |

---

## 18. Changes to `stacfs.md`

`stacfs.md` remains the statement of motivation.
These parts are superseded:

| `stacfs.md` | Replaced by |
| -- | -- |
| §3 layout: `.catalog/`, `page_N/`, `.pagination/`, `browse/`, hand-picked files | §3, §7 |
| §3 and §7 symlink targets `../../../items/page_X/…`, `../../collections/…`, `../../{catalog}/…` (two of the three are wrong by one level) | §4.3 computed targets |
| §3 and §10.1 `{catalog}__{item_id}` naming | §4.3 hierarchical `items/{cat}/{coll}/{id}` |
| §4 per-catalog `auth`; `read_only`; `follow_next_automatically` | §9.2 credentials list; options removed |
| §5 "search is the core operation" | §1: direct mapping is primary |
| §5 lifecycle and §7 `write`/`unlink` rules | §6.3 |
| §5 "items not reachable by page traversal return `ENOENT`" | §4.3 by-ID resolution |
| §6 `.warning` sibling files; full download into memory | §8.2 `access` file; disk spool |
| §8 "kernel page cache makes repeat reads free" | §11 (holds only with `auto_cache` and stable `st_mtime`) |
| §10.2 `:` → `__` mapping ("colons are not valid in filenames") | §4.2 (colons are valid on Linux) |
| §10.3 browse tiles | §16 |
| `.help` files in every directory | `/.stac/help.md` |

---

## 19. Testing

| Layer | Method | Workers |
| -- | -- | -- |
| Names | Round-trip `decode(encode(x)) == x` over generated strings; reserved-name and long-name cases | parallel |
| Paths | Grammar table: path → `Location` or `ENOENT` | parallel |
| Queries | Path form and `query.json` form canonicalize to the same key; segment order invariance; value typing | parallel |
| Result sets | Mock backend with cursor pages: lazy execution, limit, count kinds, TTL, partial state, merge order | parallel |
| Symlinks | For every scope and query depth: `posixpath.normpath(join(dirname(link), target))` equals the canonical path | parallel |
| Projection | Fixture objects → expected entries; reserved-name collisions; redaction | parallel |
| Assets | Mock range server: byte-exact reads, 200-instead-of-206 → spool, size order, single-flight | parallel |
| Response validation (regression, D22) | Fake servers for each row of §19.1: 206 with wrong offset, missing `Content-Range`, short or truncated body; 200 above the size limit, declared and undeclared; cross-origin redirect to an HTML login page; same-origin HTML accepted as data; 202 bot challenge; zero-length and negative ranges | parallel |
| Retries (regression) | 429 with `Retry-After` in seconds, as a past date, and above the limit; exponential backoff; last status reported after the final attempt; no retry for 400, 401, 403, 404, 409, 501; connection errors retried | parallel |
| Anonymous S3 (regression) | Fake S3: region probed once per bucket; regional virtual-host URL; path style for dotted buckets; key encoded exactly once; configured credentials sign with their own region; invalid bucket names, ports, user info, empty keys, and malformed region headers refused before any request | parallel |
| Provider API quirks (regression) | Collections paged by `next`, foreign `next` and cycles stop; landing 404 retried with slash; items 501 → empty; HTML or non-object JSON → named error | parallel |
| VRT | Generated VRT opens in GDAL; pixel equality against direct reads of a local fixture COG | parallel |
| Policy and credentials | Catalog href to `file:///etc/passwd` from an HTTP catalog → refused; `169.254.169.254` → refused; credential absent on other origins and on cross-origin redirects; redaction in `config.json`, hrefs, logs | parallel |
| Paging (regression, every backend) | Mock server whose pages differ and that ignores `page=`: page 1 differs from page 0; no request contains `page=`; relative `next` resolved; end of links → end of result set; cross-origin, scheme-downgrade, and protocol-relative `next` links not followed; cycle stops; concurrent readers get the correct pages | parallel |
| Token credentials (regression) | Fake token endpoint: blob URL signed, existing query kept, token reused per container and refreshed before expiry, subscription key only on the token request, look-alike hosts (`….blob.core.windows.net.evil.example`), `http`, invalid container names, and already-signed URLs not signed; malformed token response → error; no `sig` in exception text | parallel |
| `StacFS` callbacks | Direct calls without a mount | parallel |
| Mount | Real mount: `ls`, `cat`, `readlink`, `echo … > query.json` twice, Python write, rename refused, `find -L` over a result set | single worker |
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
| Earth Search (Element 84) | API | HTTPS (S3 public) | 206 |  |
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
| Copernicus Data Space (ESA) | API | `s3://eodata` on CDSE S3; HTTPS OData alternate needs an OIDC token | 401 without token | 429 under load; collections paged (443); S3 endpoint is not AWS (§9.6) |

Copernicus Data Space limits each user to 4 connections and 20 MB/s; range support of its S3 service is not yet measured, because it needs credentials.
The current static backend lists only the root's direct children and does not cache documents, so Overture and LINES are covered only at fetch level until the static backend of §14 exists.

---

## 20. Build plan

Each increment lists its test, implementation sketch, and completion check.

### Phase 1 — Foundation

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P1.1 | `names.py` | Round-trip, reserved, long names | Percent-encoding plus hash suffix | All cases pass |
| P1.2 | `paths.py` | Grammar table | Pure parser to `Location` | Every row passes; no I/O |
| P1.3 | `config.py` | Credentials list, env substitution, redaction, catalog-name check | Dataclasses | Redacted output contains no secret |
| P1.4 | `policy.py` | Policy cases (§19) | Scheme, host, and prefix matching | All policy cases pass |
| P1.5 | `fetch.py` | Ranged and full reads; policy applied on every call; no credential on other origins | Relay to fsspec (§9.4) | Policy tests pass through `fetch.py`; §9.4 checks 1–3 recorded |
| P1.6 | `cache.py` | TTL, LRU, single-flight under threads | Locks and per-key futures | Concurrent misses cause one load |

### Phase 2 — Direct mapping

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P2.1 | `backends/` | Mock API and static fixture: root, collections, item by ID, first page | `Backend` protocol | Both backends pass the same contract tests |
| P2.2 | `project.py` | Projection fixtures | Generic rule (§7) | Expected entries; hrefs redacted |
| P2.3 | `assets.py` | Range, spool, size | §8 | Byte-exact against fixture |
| P2.4 | `nodes.py` | `Location` → node with mock backends | Dispatch table | Children and bytes match fixtures |
| P2.5 | `filesystem.py` read callbacks | Direct calls | resolve → node → dispatch | `ls`/`cat` semantics without mount |
| P2.6 | `cli.py` mount | Real mount; check that kernel options reach libfuse | `ro=False`, `use_ino=True`, options | Earth Search: `ls collections`, `cat properties/eo:cloud_cover`, rasterio window read on `data.tif` |

### Phase 3 — Queries

| # | Increment | Test | Sketch | Done when |
| -- | -- | -- | -- | -- |
| P3.1 | `query.py` | Canonicalization, path parsing, item-search parsing | Immutable `Query` | Both forms produce equal keys |
| P3.2 | `resultset.py` | Mock cursor backend | §5 | All result-set tests pass |
| P3.3 | Path queries in `paths.py` and `nodes.py` | Query directories at all three scopes | §6.2 | Symlink tests pass; `results.tsv` order matches server order |
| P3.4 | `search.py` and write callbacks | Mount test with shell and Python writes | §6.3 | Re-write works; invalid JSON reported in `status.json` |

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
| Q4 | Can the URL policy check the connected address under fsspec, for each protocol? | P1.5 | Prototype (§9.4 check 2) |
| Q7 | Default values (limits, TTLs, timeouts, block size). | P4.3 | Measurement |

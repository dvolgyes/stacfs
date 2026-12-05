# stac_fs — Design Plan (mfusepy-based)

> **Status:** Design only. No implementation yet.
> Grounded in `stac_fs.md` (spec), the mfusepy developer guide, and the
> `tboardfs` case study (`../deepconv.ai/tboardfs`).

---

## 1. Architectural overview

stac_fs is a **read-mostly virtual filesystem** that mounts one or more STAC
catalogs (dynamic STAC API or static STAC) as a POSIX tree.

### Primary use case: direct catalog mapping

The core operation is **direct mapping**: mount a catalog → browse collections →
navigate to a specific item by ID → inspect its metadata → read pixel data from
its assets. An agent knows (or discovers via `ls`) a collection and item ID, then
drills in:

```
/{cat}/collections/{coll}/items/{item_id}/assets/B04/data.tiff
```

This is the **hot path**. It involves zero search, zero pagination, zero state.
Every component (`PathResolver`, `CatalogBackend`, `CogProxy`) is optimized for
this: given a structured path, fetch the JSON object, proxy the range reads.

### Advanced feature: search

Search (`search/{query}/...`) is an **advanced feature** layered on top. Agent
workflows that start with `mkdir search/my_query; echo '{...}' > query.json`
work identically to the spec's §5 lifecycle, but the filesystem is fully useful
without ever creating a search directory. The search lifecycle introduces the
only mutable surface (`mkdir`, writing `query.json`, `unlink`, `rmdir`);
everywhere else the filesystem is `EROFS`.

Two deployment modes are unified behind one directory grammar:

| Mode | Source | Search mechanism |
|---|---|---|
| `stac_api` | REST `/search` endpoint | Server-side search, paginated |
| `static_stac` | Tree of JSON files (file/http/s3/azure) | Client-side filtering, paginated linear scan |

> **Implication for priority:** In the build plan (§18), direct mapping (path
> router, backends, COG proxy, item/asset nodes) comes **first**. Search
> lifecycle, controlled mutations, symlinks, and browse tiles are **Phase 3**.

### Core architectural decision: no eager tree

`tboardfs` builds a full in-memory virtual tree dict and walks it in callbacks.
**That model is rejected for stac_fs** because STAC catalogs contain millions
of items (Sentinel-2: 20M+). Eager materialization would exhaust daemon memory
and make `ls` catastrophic.

Instead, stac_fs is **a filesystem as a function of path**:

1. A **path namespace router** (`paths.py`) parses every FUSE path into a typed
   `Location` (catalog / collection / item / asset / search / browse / meta).
2. Each `Location` resolves to a **virtual node** (`nodes.py`) that knows how to
   *list its children lazily* and *materialize its bytes lazily*.
3. The three core callbacks (`getattr`, `readdir`, `read`) are thin: resolve →
   node → dispatch. No global tree is ever built.

Lazy regions fetch from the backend on first access and cache the result. Pages
(`items/page_N/`) are fetched only when `ls`'d. Count queries are triggered only
by reading `.pagination/count.txt`.

### Mount-boundary separation (from tboardfs)

Domain logic never imports mfusepy. The CLI creates the concrete operations
class at the mount boundary:

```python
# stac_fs/cli.py
from mfusepy import FUSE, Operations
from stac_fs.filesystem import StacFS

class MountedStacFS(StacFS, Operations):
    """Concrete mfusepy operations class."""

FUSE(MountedStacFS(...), str(mountpoint), foreground=foreground, ro=True)
```

`StacFS` is fully testable without a live mount: unit tests call `getattr`,
`readdir`, `read`, `mkdir`, `write`, `unlink` directly on the object, exactly as
`tboardfs.tests` does for `TensorBoardFS`.

---

## 2. Path namespace router (the core / hardest sub-problem)

### Grammar

The virtual path is a positional grammar. Each segment narrows the location.
Colons in STAC property names map to `__` in filenames (e.g. `eo:cloud_cover`
→ `eo__cloud_cover.json`).

```
/                                          → ROOT
/.stac/{config.json,catalogs.json}         → META_GLOBAL
/{cat}                                     → CATALOG_ROOT
/{cat}/.catalog/{catalog.json,...}         → CATALOG_META
/{cat}/collections                         → COLLECTIONS_DIR
/{cat}/collections/{coll}                  → COLLECTION
/{cat}/collections/{coll}/{collection.json,extent.json,description.md,
                          license.txt,keywords.txt,providers.json,
                          summaries.json}                  → COLLECTION_FILE
/{cat}/collections/{coll}/summaries/{prop}.json           → SUMMARY_FILE
/{cat}/collections/{coll}/items                           → ITEMS_DIR
/{cat}/collections/{coll}/items/.pagination/{page_size,count}.txt
/{cat}/collections/{coll}/items/page_{N}                  → ITEMS_PAGE
/{cat}/collections/{coll}/items/page_{N}/{item}           → ITEM
/{cat}/collections/{coll}/items/{item}        ← CANONICAL BY-ID (see §9)
/{cat}/collections/{coll}/items/page_{N}/{item}/{item.json,bbox.geojson,
                          datetime.txt,properties.json}    → ITEM_FILE
/{cat}/collections/{coll}/items/.../{item}/assets/{key}/{asset.json,href.txt,
                          roles.txt,type.txt,size.txt,data.{ext}} → ASSET_FILE
/{cat}/collections/{coll}/browse/{z}/{x}/{y}.png          → BROWSE_TILE
/{cat}/collections/{coll}/search/{query}                  → SEARCH_DIR (coll)
/{cat}/collections/{coll}/search/{query}/{query.json,count.txt,
                          results.geojson,context.json}    → SEARCH_FILE
/{cat}/collections/{coll}/search/{query}/items/{item}     → SEARCH_SYMLINK
/{cat}/search/{query}/...                                 → SEARCH_DIR (catalog)
/search/{query}/...                                       → SEARCH_DIR (global)
```

### `Location` model

A frozen dataclass (sum type). The resolver returns one variant or raises
`FileNotFoundError` (translated to `ENOENT` by the caller). Variants:

- `Root`, `MetaGlobal(file)`, `CatalogRoot(cat)`
- `CatalogMeta(cat, file)`, `CollectionsDir(cat)`, `Collection(cat, coll)`
- `CollectionFile(cat, coll, file)`, `SummaryFile(cat, coll, prop)`
- `ItemsDir`, `ItemsPaginationFile(cat, coll, file)`, `ItemsPage(cat, coll, n)`
- `Item(cat, coll, item, *, via_page)` / `ItemFile(...)`
- `AssetDir`, `AssetFile(cat, coll, item, key, file)`
- `BrowseTile(cat, coll, z, x, y)`
- `SearchDir(scope, query)`, `SearchFile(scope, query, file)`, `SearchSymlink(scope, query, item)`

where `scope ∈ {Collection(cat,coll), Catalog(cat), Global}`.

### Resolution strategy

`PathResolver.resolve(path) -> Location`:

1. Normalize via `posixpath.normpath`, split into parts (reuse tboardfs's
   `_Paths.path_parts` pattern).
2. Match top-level: `.stac` → meta; `search` → global search; else catalog.
3. Within a catalog, match the fixed sub-structure (`collections`, `search`,
   `.catalog`) positionally.
4. Within `collections/{coll}`, branch on `items` / `search` / `browse` /
   `summaries` / known meta files / else `ENOENT`.
5. Within `items`, distinguish `page_{N}` (numeric suffix) from a bare item id
   (canonical by-id path, §9) and `.pagination`.

The resolver is **pure**: it only parses structure, performs no I/O. Existence
of the referenced object (does this collection exist? this item?) is checked by
the node layer with backend calls + cache. This separation keeps the resolver
trivially testable and avoids network calls during path parsing.

---

## 3. Virtual node model

`nodes.py` defines a `Node` abstraction returned by a `NodeProvider` keyed on
`Location` variant:

| Node kind | `is_dir` | children source | bytes source |
|---|---|---|---|
| `DirNode` | yes | provider.list_children(loc) | — |
| `FileNode` | no | — | provider.materialize(loc) |
| `SymlinkNode` | no | — | `readlink` target string |
| `ControlNode` | no | — | `b""` (like tboardfs `.cache`) |

`StacFS._lookup(path)` = `resolver.resolve(path)` → `provider.node_for(loc)`.
`provider` holds references to backends, caches, and the search registry.

Children are listed lazily and **sorted deterministically** (alphabetical for
items/pages; fixed order for meta files) so `readdir` output is stable.

---

## 4. mfusepy callback mapping

| Callback | Behavior | Notes |
|---|---|---|
| `getattr(path, fh=None)` | Resolve → node. Dir: `S_IFDIR\|0o555`, nlink=2. File: `S_IFREG\|0o444`, `st_size=len(materialize())` for small synthetic files; for `data.{ext}` use cached Content-Length (HEAD once) or asset `size.txt`. Symlink: `S_IFLNK\|0o777`, `st_size=len(target)`. `use_ns=True` → integer ns timestamps. | `st_size` for data assets must avoid a HEAD per stat (see §7). |
| `readdir(path, fh)` | Resolve to `DirNode`; return `[".","..", *sorted(children)]`. For **large dirs** (`items/page_N`, search `items/`, `collections`) use `readdir_with_offset` instead (see §5). | |
| `readdir_with_offset(path, offset, fh)` | Yield entries with monotonic offsets so libfuse can resume. Required for any directory that may exceed the filler buffer (~tens of entries) — item pages and search result dirs. | Per `readdir_with_offset.py` example. |
| `open(path, flags)` | Validate path exists & is a file. Return an integer handle registered in `HandleRegistry` (§6). For `data.{ext}`, the handle owns a `CogProxySession`. For `query.json` write, the handle owns a `WriteBuffer`. `0` is acceptable for trivial synthetic files (no per-handle state needed). | Default `raw_fi=False`. |
| `read(path, size, offset, fh)` | Resolve → `FileNode`. Synthetic files: slice materialized bytes. `data.{ext}`: `CogProxy.read_range(offset, size)` (§7). Raise `EISDIR` for dirs. | |
| `release(path, fh)` | Close handle: end COG session, discard write buffer (writes are committed in `write`/`flush`). | |
| `readlink(path)` | Resolve to `SearchSymlink`; return canonical target path (§9). | |
| `mkdir(path, mode)` | Allow only under a `search/` parent; create a `SearchDir` entry in `SearchRegistry` (empty, no query yet). Else `EROFS`. | |
| `create(path, mode, fi=None)` | Allow only for `query.json` inside an existing `SearchDir`; allocate `WriteBuffer` handle. Else `EROFS`. | |
| `open(..., O_WRONLY)` on `query.json` | Same as create path; handle owns `WriteBuffer`. | |
| `write(path, data, offset, fh)` | Append to the handle's `WriteBuffer`. Return `len(data)`. Only valid for `query.json` handles; else `EROFS`. | |
| `flush(path, fh)` | For `query.json`: when the buffer is complete (final flush on close), validate JSON against search schema and, on success, trigger search via `SearchRegistry.commit(query_path, bytes)` (§8). | |
| `unlink(path)` | Allow only for `query.json` (clears that search's results) or a `search/{query}` dir's control file. Else `EROFS`. | Mirrors tboardfs controlled-mutation pattern. |
| `rmdir(path)` | Allow only for an empty `search/{query}` dir (removes the search workspace). Else `EROFS`. `ENOTEMPTY` if results present (or auto-clear? — see open question Q3). | |
| `symlink(target, source)` | `EROFS` (search symlinks are system-generated, not user-created). | |
| `rename(old,new)` | `EROFS`. | |
| `truncate`, `chmod`, `chown`, `mknod`, `write` (non-query) | `EROFS`. | |
| `statfs(path)` | Synthetic `statvfs`: large `f_blocks/f_bfree`, block size 4096. Reports a generous read-only device. | |
| `utimens(path, times=None)` | `EROFS` (or no-op `0` for query.json mtime). | |
| `destroy(path)` | Close all HTTP sessions, flush caches, release backends. | |

### Class attributes

```python
class StacFS:
    use_ns = True              # integer nanosecond timestamps
    # nothreads=False in production; nothreads=True in dev/tests
```

We do **not** enable null-path mode (`flag_nullpath_ok`) initially: path
resolution is cheap (pure parse) and we want `path` available in every callback
for simplicity. Revisit if profiling shows path re-resolution is hot.

---

## 5. Large directories: `readdir_with_offset`

Item pages (up to `page_size`, default 100) and search result `items/` (up to
`search_limit`, default 500) can exceed libfuse's filler buffer. Per the mfusepy
docs, plain `readdir` restarting at 0 each call is insufficient for these.

Implement `readdir_with_offset(path, offset, fh)` for:
- `collections/` (could be hundreds),
- `items/page_N/` (up to page_size),
- `search/{q}/items/` (up to search_limit),
- `items/.pagination/` (tiny, but uniform code path).

Entries get monotonically increasing offsets starting at 1 (per the
`readdir_with_offset.py` example). The provider returns a sorted, indexed list
and the callback slices `[offset:]`.

For small fixed meta directories (`.stac/`, `.catalog/`, collection root files)
plain `readdir` is fine.

---

## 6. File-handle model

`HandleRegistry` (in `filesystem.py` or `handles.py`): a thread-safe map
`int fh → Handle` with a monotonic counter. Handles:

| Handle type | Owns | Used by |
|---|---|---|
| `SyntheticHandle` | nothing (or pre-materialized bytes) | metadata files |
| `CogHandle` | `CogProxySession` (HTTP conn + byte cache cursor) | `data.{ext}` |
| `WriteHandle` | `WriteBuffer` (bytearray + complete flag) | `query.json` |

`open` returns the `fh`; `read`/`write`/`flush`/`release` look up by `fh`. This
follows the default `raw_fi=False` pattern from the mfusepy file-handles guide.

For `data.{ext}`, keeping a per-open `CogProxySession` lets the HTTP client
reuse a connection across the many range reads GDAL issues for one file open,
and ties the kernel's `keep_cache` lifetime to the open handle.

---

## 7. COG / data-asset proxy (key performance story)

### The simplifying insight

The virtual `data.{ext}` is a **byte-exact proxy of the remote file**. FUSE
`read(offset, size)` maps 1:1 to an HTTP `Range: bytes=offset-(offset+size-1)`.
GDAL/rasterio opening the virtual path issue their own reads (TIFF header, IFDs,
tile bytes); we proxy each as a range request. **We do not parse TIFF
structure.** This is correct because a COG is just a regular file on the remote
side; the "cloud-optimized" property is what makes range reads efficient, not a
property the proxy must understand.

Falsifiability: if a remote store rejects range requests, or the asset is a
non-COG GeoTIFF, range reads still work but become inefficient (many small
requests, or no overviews). The spec already mandates the fallback: standard
GeoTIFF → full download on first read, warn via `data.{ext}.warning`.

### `CogProxy` design (`cog.py`)

```
CogProxy(asset_url, fetcher, pixel_cache)
  content_length() -> int          # HEAD once, cached; or asset.size if known
  read_range(offset, size) -> bytes
```

- `content_length()`: prefer asset metadata `size` field; else one `HEAD`
  request, cached in the JSON cache keyed by URL. This is what `getattr` uses
  for `st_size` so we avoid a HEAD per `stat`.
- `read_range`: check `PixelCache` (LRU byte ranges); on miss, issue
  `Range:` GET via `fetcher`; store in cache; return bytes. Coalesce tiny
  adjacent reads into a larger block fetch (e.g. min 64 KiB) to amortize RTT,
  capped so we don't fetch the whole file.

### Asset-type dispatch (`materialize.py`)

| Asset `type` | `data.{ext}` behavior |
|---|---|
| `image/tiff; ...profile=cloud-optimized` | `CogProxy` range proxy (no warning) |
| `image/tiff` (non-COG) | full-fetch buffer on first read + `data.tiff.warning` sibling |
| `image/jpeg`, `image/png`, `application/json`, `application/xml`, `application/geo+json` | full fetch (small); serve from buffer |
| `application/x-netcdf`, `application/zarr` | range proxy if backend supports ranges; else full-fetch + warning |
| unknown / `octet-stream` | `data.bin` + full-fetch + warning |

`size.txt` and `type.txt` siblings are generated from asset metadata without
touching the data file.

### Why not parse TIFF for tile-aware caching?

YAGNI. The byte-range proxy + LRU already makes repeated overlapping window
reads cheap (kernel page cache + pixel cache). Tile-aware prefetch is a future
enhancement for a dedicated "COG FS" (the spec §12 explicitly leaves this open).
Profiling must prove the simple proxy inadequate before adding TIFF parsing.

---

## 8. Search lifecycle (`search.py`) [ADVANCED FEATURE]

> Search is an advanced feature. The primary use case is direct catalog
> navigation (catalog → collection → item by ID → assets), which requires
> no search state, no `query.json`, no symlinks, no controlled mutations.
> This section describes the search lifecycle, which is fully functional but
> is not on the critical path for a first mount.

### `SearchRegistry`

In-memory, thread-safe, keyed by `Location(scope, query_name)`. Entry:

```python
@dataclass
class SearchState:
    query: dict | None          # parsed query.json
    raw_bytes: bytes | None     # last written query.json content
    result: SearchResult | None # matched, returned, items[], featurecollection
    error: str | None           # last validation/search error
    committed_at: float
```

### Lifecycle (matches spec §5)

| FUSE action | Effect |
|---|---|
| `mkdir search/{q}` | Create empty `SearchState(query=None)`. |
| `create`/`open`+`write` `query.json` | Buffer bytes in `WriteHandle`. |
| `flush`/`release` of `query.json` | `commit`: parse JSON, validate against `search_schema.json`, execute search via backend(s), store `SearchResult`. On validation error: keep `error`, do not execute; reads of `query.json` return the written bytes; reads of `count.txt`/`results.geojson` return an error file or `ENOENT`. |
| Re-write `query.json` | Re-commit: replace `result`. |
| `unlink query.json` | Clear `result` (keep the dir). |
| `rmdir search/{q}` | Remove the entry. |
| `read count.txt` | `result.context.matched` (or `returned` if `matched` unknown). |
| `read results.geojson` | Serialized `FeatureCollection` (capped at `search_limit`). |
| `read context.json` | `{matched, returned, limit}`. |
| `readdir items/` | `result.items` → symlink names (§9). |

### Scope fan-out

- `Collection(cat,coll)`: single backend search.
- `Catalog(cat)`: search across all collections in that catalog (STAC API
  supports cross-collection `/search`; static = filter all collections).
- `Global`: fan out to every configured catalog; merge results with
  `{catalog}__{item_id}` naming. Concurrent fan-out via a thread pool
  (libfuse callback must block, so use a bounded pool inside the callback).

### Validation

JSON Schema for the STAC search body is fetched/cached from
`/{cat}/.catalog/search_schema.json` for API catalogs; a bundled fallback schema
for static catalogs. Invalid query → `error` field, no search executed, a
`query.json.error` sibling file (or `EINVAL` on commit — see Q4).

---

## 9. Symlink semantics & canonical by-ID item access

### The problem

The spec lays search symlinks as `items/{item} -> ../../../items/page_X/{item}`.
But pages are lazy and the item may live on page 47, which hasn't been fetched.
The spec also says items unreachable by page traversal → `ENOENT`. That makes
search results fragile: the best match might be unresolvable.

### Decision: canonical by-ID item path (Q1 resolved)

Introduce a **canonical by-id item path**:

```
/{cat}/collections/{coll}/items/{item_id}/        ← direct access, primary
/{cat}/collections/{coll}/items/page_{N}/{item}/  ← browse-only convenience
```

Resolving the by-ID path issues `GET /collections/{coll}/items/{item_id}` (API)
or a catalog lookup (static — may be ENOENT if the item hasn't been encountered
by page traversal). Search symlinks point to this canonical path:

```
search/{q}/items/{item}  ->  ../../items/{item}
```

`page_N/{item}` remains as a browse-only view. The same `Item` node is returned
whether reached via `page_N/{item}` or `items/{item}`. Benefits:

- Every search result is resolvable regardless of which page it lives on.
- Stable canonical URL for each item, matching STAC API's native
  `GET /collections/{coll}/items/{id}` addressing.
- The `items/` directory at the collection level is just a list of pages
  (for browsing) plus the implicit by-ID access path.

`readlink` returns the relative target; `getattr` returns `S_IFLNK`.

---

## 10. Backend abstraction (`backends/`)

```python
class CatalogBackend(Protocol):
    name: str
    kind: Literal["stac_api", "static_stac"]
    async def catalog() -> dict
    async def collections() -> list[dict]            # summaries, paginated
    async def collection(cid) -> dict
    async def search(params: SearchParams) -> SearchResult
    async def item(cid, iid) -> dict | None
    async def items_page(cid, page, page_size) -> ItemPage
    async def conforms_to() -> list[str]             # API only
```

Two implementations share a `Fetcher` (§11):

- `StacApiBackend`: uses `/collections`, `/collections/{id}/items`,
  `/search`, `/collections/{id}/items/{id}`. Handles STAC API pagination via
  `next` links / `context` extension. Detects conformance classes from landing
  page (`conforms_to.txt`).
- `StaticStacBackend`: walks child links from root `catalog.json`; resolves
  `Collections`-typed children into collections; items via collection child
  links; search = client-side filter over traversed items (with the spec's
  `client_side_warning.txt`). No `/search`.

> **Async note:** FUSE callbacks are synchronous (libfuse threads). Two options:
> (a) synchronous `httpx2.Client` with a connection pool — simplest, correct;
> (b) async `httpx2.AsyncClient` + `anyio` bridge. **Decision: start
> synchronous (a)**; revisit if concurrency profiling shows head-of-line
> blocking. The guidelines prefer simplicity until profiling proves otherwise.

---

## 11. Fetcher + auth (`fetch.py`, `auth.py`)

`Fetcher` resolves a URL to bytes / range, dispatching by scheme:

| Scheme | Backend |
|---|---|
| `file://` / bare path | `pathlib` |
| `http://`, `https://` | `httpx2.Client` (shared pool) with auth headers/params injected |
| `s3://` | `httpx2` + stdlib SigV4 presigner (no boto3). `AWSSigner(region, key, secret)` generates pre-signed HTTPS URLs from s3:// paths using hmac+hashlib. Then issue `Range:` GET via `httpx2` to the signed URL. Auth type `aws_credentials` provides the signing key pair + region. |
| `https://...blob.core.windows.net` | Azure range GETs with SAS token |

`Auth` providers (per config §12) produce either (header dict, query params, or
signed URL) for a given request. Types: `none`, `bearer`, `header`,
`query_param`, `aws_credentials`, `azure_sas`, `azure_connection_string`.
Bearer tokens support `auth_refresh_command` for expiry.

All credential reads support `${ENV_VAR}` substitution at config load time.

---

## 12. Configuration (`config.py`)

- Auto-detect YAML/JSON by extension; parse into a typed `Config` dataclass.
- `${ENV_VAR}` substitution.
- `CatalogConfig(name, description, kind, url, auth)`.
- `MountOptions(timeout_seconds, max_retries, user_agent, page_size,
  search_limit, follow_next_automatically, read_only, json_cache_ttl_seconds,
  pixel_cache_bytes, http_cache_dir, auth_refresh_command)`.
- Resolved config exposed at `.stac/config.json` **with secrets stripped**
  (auth values replaced by `"<redacted>"`).
- `catalogs.json` lists catalogs + a lazily-updated connection status.

Config validation is fail-fast at mount: unknown auth type, missing env var,
unreachable URL (optional probe) → raise immediately.

---

## 13. Caching (`cache.py`)

| Cache | Type | Key | Value | TTL / size |
|---|---|---|---|---|
| `JsonCache` | TTL dict (thread-safe) | `(catalog, object_kind, id)` | parsed STAC JSON | `json_cache_ttl_seconds` (300) |
| `PixelCache` | LRU byte ranges | `(url, (offset, length))` | `bytes` | `pixel_cache_bytes` (128 MiB) |
| `ContentLengthCache` | TTL dict | `url` | `int` | long TTL (size is stable) |
| `HttpCache` (optional) | on-disk | URL | raw response | HTTP caching rules + `http_cache_dir` max |
| Kernel page cache | free | — | — | — |

Caches are **per-`StacFS` instance**, injected (no globals per AGENTS.md).
Thread safety: `JsonCache`/`ContentLengthCache` use a `threading.Lock` +
double-checked get; `PixelCache` uses an LRU with a lock.

---

## 14. Concurrency

- libfuse is multithreaded by default. All shared state (caches, search
  registry, handle registry, backend HTTP clients) must be thread-safe.
- `nothreads=True` during development and unit tests for reproducibility.
- Backends use a shared `httpx2.Client` with a connection pool (thread-safe).
- Search fan-out uses `concurrent.futures.ThreadPoolExecutor` (bounded).
- No module-level mutables; everything injected into `StacFS`.

---

## 15. Error mapping (`errors.py`)

Mirror tboardfs's helper:

```python
from mfusepy import FuseOSError
def fuse_error(errno: int) -> Exception: return FuseOSError(errno)
```

| Situation | errno |
|---|---|
| Unknown path / missing object | `ENOENT` |
| `readdir` on a file | `ENOTDIR` |
| `read` on a directory | `EISDIR` |
| Any mutation outside `search/` | `EROFS` |
| Invalid query.json (on commit) | `EINVAL` (or error file — Q4) |
| Backend HTTP 401/403 | `EACCES` |
| Backend HTTP 404 | `ENOENT` |
| Backend HTTP 5xx / timeout (after retries) | `EIO` |
| Range request unsupported + huge file | `EIO` (with logged warning) |
| Non-empty search dir `rmdir` | `ENOTEMPTY` |

Unhandled exceptions → mfusepy logs + returns `EINVAL` (keeps mount alive).

---

## 16. Module layout

One responsibility per file (AGENTS.md). `stac_fs/` package:

```
stac_fs/
├── __init__.py
├── cli.py              # click entry, loguru, mount boundary (MountedStacFS)
├── errors.py           # fuse_error helper
├── paths.py            # PathResolver, Location sum type, _Paths helpers
├── nodes.py            # Node/DirNode/FileNode/SymlinkNode, NodeProvider
├── filesystem.py       # StacFS domain class (callbacks) — NO mfusepy import
├── materialize.py      # bytes materialization per file kind
├── model.py            # dataclasses: Catalog, Collection, Item, Asset,
│                       #   SearchQuery, SearchParams, SearchResult, ItemPage
├── config.py           # Config, CatalogConfig, MountOptions, env subst.
├── auth.py             # Auth providers
├── fetch.py            # Fetcher (file/http/s3/azure range fetch)
├── cache.py            # JsonCache, PixelCache, ContentLengthCache
├── cog.py              # CogProxy (byte-range proxy)
├── search.py           # SearchRegistry, query validation, execution
├── backends/
│   ├── __init__.py     # CatalogBackend Protocol
│   ├── stac_api.py     # StacApiBackend
│   └── static_stac.py  # StaticStacBackend
├── browse.py           # browse tile generation (PHASE 3 / deferred)
└── constants.py        # fixed dirs, defaults, mime→ext map
tests/
├── test_paths.py
├── test_nodes.py
├── test_materialize.py
├── test_config.py
├── test_auth.py
├── test_cache.py
├── test_cog.py
├── test_search.py
├── test_backends_api.py        # mock STAC API
├── test_backends_static.py     # local fixture catalog
├── test_filesystem.py          # StacFS without mount
├── test_mount.py               # slow: real FUSE mount + ls/cat
└── integration/
    ├── test_earth_search.py    # real public catalog, single-worker
    └── fixtures/               # tiny static STAC catalog
```

---

## 17. Testing strategy

| Layer | How | Workers |
|---|---|---|
| Pure logic (paths, nodes, materialize, config, auth, cache) | unit tests, no network | `pytest -n 8` |
| Backends | mock STAC API (`httpx2` mock or local fixture server) + local static fixture | `pytest -n 8` |
| `StacFS` callbacks | call `getattr`/`readdir`/`read`/`mkdir`/`write`/`unlink` directly (tboardfs pattern) | `pytest -n 8` |
| COG proxy | `httpx2` mock range server; assert byte-exact slicing + cache hits | `pytest -n 8` |
| FUSE mount | real mount via `FUSE(..., nothreads=True)` in a subprocess; `os.listdir`, `open().read()`, `os.readlink`; unmount | single worker, slow marker |
| Real catalogs | Earth Search / Planetary Computer; marked `@pytest.mark.integration` | single worker (`-p no:xdist` or `-n0`) |

Coverage target >90%. Real-catalog tests use small queries (`limit=3`) and tiny
pixel windows to keep them fast and cheap.

---

## 18. Incremental TDD build plan

Abstract plan, hardest-first; then reshuffled into dependency-valid increments.
Each increment: **Test → Implementation sketch → Verification**.
The build is organized into **three phases** reflecting the priority order:

| Phase | Focus | Priority |
|---|---|---|
| **Phase 1** | Core direct mapping (path → collection → item → assets → pixel reads) | Ship first |
| **Phase 2** | Mount infrastructure + transport (CLI, FUSE wiring, s3/azure auth) | Ship next |
| **Phase 3** | Advanced features (search, symlinks, mutations, browse tiles) | Later |

Search (H3) is explicitly deferred to Phase 3 despite being a hard problem —
the filesystem is fully functional for its primary use case without it. This
matches the user confirmation that search is an advanced feature.

### Hardest-first abstract order

1. **H1** Path namespace router — pure, no I/O; the spine everything hangs on.
2. **H2** COG byte-range proxy — the performance story; isolable behind a mock
   HTTP range server.
3. **H4** Backend abstraction (API + static) — depends on fetcher/auth.
4. **H5** Concurrency-safe caches — cross-cutting; layered under H2/H4.
5. **H3** Search lifecycle + symlink semantics — deferred to Phase 3.

### Phase 1: Core direct mapping (ship first)

These increments build the hot path: given a catalog URL and an item ID, an
agent can browse collections, reach the item, and read pixel data. Everything
is testable without a FUSE mount (tboardfs pattern).

| # | Increment | Test | Impl sketch | Verify |
|---|---|---|---|---|
| P1.1 | `paths.py`: `PathResolver` + `Location` | grammar table cases → expected `Location`/`ENOENT` | frozen dataclasses; pure parse | all grammar rows pass |
| P1.2 | `model.py` + `constants.py` | dataclass round-trips; mime→ext map | dataclasses; fixed dir set | types check |
| P1.3 | `config.py` + `auth.py` | YAML/JSON parse, `${VAR}` subst, secret strip | pydantic-free dataclasses; env subst | resolved config matches |
| P1.4 | `fetch.py` (http/file only) | mock range GET returns bytes; file:// reads | `httpx2.Client` wrapper | range + full fetch |
| P1.5 | `cache.py`: `JsonCache`, `PixelCache`, `ContentLengthCache` | TTL expiry, LRU eviction, thread safety | lock + dict / `OrderedDict` | concurrent r/w ok |
| P1.6 | `cog.py`: `CogProxy` | mock range server; byte slicing; cache hit; coalesced fetch | `content_length` HEAD-cached; `read_range` | byte-exact vs full fetch |
| P1.7 | `backends/stac_api.py` | mock API (collections, items, item-by-id) | `httpx2` calls + pagination | matches fixture |
| P1.8 | `backends/static_stac.py` | local fixture catalog traversal | link-walk | collections/items resolve |
| P1.9 | `materialize.py` | per-file-kind byte output (json, geojson, txt) | pure functions over `model` | stable serialized form |
| P1.10 | `nodes.py`: `NodeProvider` | given `Location` + mock backends → correct node/children | dispatch table | children lists match |
| P1.11 | `filesystem.py`: `StacFS` getattr/readdir/read | direct calls (no mount) against mock backends | resolve→node→dispatch | `ls`/`cat` semantics |
| P1.12 | `filesystem.py`: large dirs | `readdir_with_offset` resume across buffer boundary | offset-indexed slicing | 1000-entry dir lists fully |
| P1.13 | `filesystem.py`: handles + COG read path | open data.tiff → ranged reads → release; by-id item resolution | `HandleRegistry` + `CogHandle`; `item(cid,iid)` | rasterio window read (mock) |

**Phase 1 done when:** all P1 tests pass; direct mapping works end-to-end
(catalog config → `getattr`/`readdir`/`read` on collections, items, assets,
and COG proxy) without a live mount.

### Phase 2: Mount infrastructure + transport

| # | Increment | Test | Impl sketch | Verify |
|---|---|---|---|---|
| P2.1 | `cli.py` + mount boundary | `MountedStacFS` mounts; `ls /`, `cat .stac/config.json` | click + loguru + `FUSE(...)` | smoke test green |
| P2.2 | `fetch.py`: s3/azure + auth providers | signed range GETs via `AWSSigner` (mock creds); Azure SAS | SigV4 presigner (stdlib hmac+hashlib); `httpx2` Range: requests | range reads authed |

**Phase 2 done when:** a FUSE mount of a real catalog (Earth Search or a local
static fixture) is browsable — `ls` shows collections, `cat item.json` returns
data, `cat data.tiff` returns bytes.

### Phase 3: Advanced features (search, symlinks, browse)

| # | Increment | Test | Impl sketch | Verify |
|---|---|---|---|---|
| P3.1 | `search.py`: `SearchRegistry` | mkdir→write query.json→commit→results; rewrite; unlink | in-memory state machine | lifecycle table passes |
| P3.2 | `filesystem.py`: controlled mutations | mkdir/rmdir under search, write query.json, unlink | `SearchRegistry` wired into callbacks | spec §5 lifecycle |
| P3.3 | `filesystem.py`: readlink + search symlinks | symlink target; `readlink` returns canonical by-ID path | `readlink` callback; `SearchSymlink → Item` | search item resolves via symlink |
| P3.4 | `browse.py` | placeholder tiles / single-thumbnail | spatial index stub → see §19 | — |

**Phase 3 done when:** full spec §5 search lifecycle works; cross-catalog
search fan-out; browse tiles return valid PNG (or clear placeholder).

### Final review (end of Phase 3)

Integration test for the full agent discovery sequence (spec Appendix),
cross-catalog search fan-out, concurrency stress (multithreaded mount +
repeated reads), and a blind-spot pass on edge cases (empty collections,
items with no assets, missing `size`, 5xx backends, token refresh
mid-mount).

---

## 19. Deferred / explicitly out of scope for v1

| Feature | Reason | Placeholder |
|---|---|---|
| **Browse tile mosaic** (`browse/{z}/{x}/{y}.png`) | Spatial index + image compositing is a sub-project; not on the critical agent path. | `browse.py` returns a single thumbnail or `ENOENT`; full impl in Phase 3 (P3.4). |
| **Saved queries across remounts** | Spec §10.4 marks this future. | In-memory only for v1. |
| **Tile-aware COG prefetch** | YAGNI until profiling. | Byte-range proxy + LRU. |
| **Async backends** | Simplicity; revisit on profiling. | Synchronous `httpx2`. |
| **STAC ingestion / writes** | Spec §11: by design read-only. | — |
| **Full search lifecycle** | Advanced feature — primary use case is direct mapping. | In Phase 3 (P3.1–P3.3). Basic `items/` browsing without search works in Phase 1. |

---

## 20. Open questions (need confirmation before implementation)

### Resolved decisions

| # | Question | Decision | Where documented |
|---|---|---|---|
| Q1 | Canonical by-ID item path vs. page-only? | **Canonical by-ID** (`items/{item}`). Search symlinks target it. Page paths (`page_N/{item}`) are browse-only convenience. | §9 |
| Q6 | `s3://` access: boto3 vs httpx2? | **httpx2 + stdlib SigV4 presigner** (hmac+hashlib). No boto3. `AWSSigner` generates pre-signed HTTPS URLs; range reads go through `httpx2`. | §11 |

### Resolved (all remaining questions answered)

| # | Question | Decision | Where documented |
|---|---|---|---|
| O1 | `data.{ext}` extension derivation? | **From `href` if possible, fallback to MIME type.** Extracts the suffix from the asset URL (e.g., `.tiff` from `.../B04.tiff`). If that fails, derive from the MIME `type` field using a hard-coded map. | §7 (reference: `materialize.py`) |
| O2 | `rmdir search/{q}` with results? | **Auto-clear.** The search dir is removed, results discarded. Simpler semantics; `rmdir` succeeds even with children. | §8 (reference: `search.py`) |
| O3 | Invalid `query.json` on commit? | **Return `EINVAL` from `flush`.** The agent gets the error immediately. No need for a sibling error file; the agent can inspect the written `query.json` to debug. | §4 callback table, §8 |
| O4 | `st_size` for `data.{ext}` when size unknown? | **HEAD-cached `ContentLengthCache`.** Do a HEAD on first access, cache the result (long TTL). Never return 0 for a real file — breaks tools like `gdalinfo`. The `size.txt` sibling can also provide the hint. | §7 (`CogProxy`) |
| O5 | Null-path mode? | **Enable `flag_nullpath_ok = True`.** Skip path re-resolution on `read`/`release`/`getattr` after `open`. The `HandleRegistry` maps `fh` → object identity, so path lookup is redundant. Perf win for repeated reads on the same open file (the GDAL/rasterio pattern). | §4 class attributes |

---

## 21. Design rationale summary (why this shape)

- **No eager tree** → handles 20M-item catalogs; the router is O(path depth).
- **Byte-range COG proxy (no TIFF parsing)** → correct, simple, cacheable; the
  hard part becomes an HTTP range problem, not a codec problem.
- **Mount-boundary separation** → `StacFS` testable without a kernel mount
  (tboardfs pattern).
- **Controlled mutations only under `search/`** → read-only guarantee
  everywhere else; mirrors tboardfs's cache-control-via-unlink pattern.
- **Canonical by-ID items** → search results always resolvable; matches STAC
  API's native item addressing (confirmed Q1).
- **SigV4 over boto3** → s3:// access via httpx2 + stdlib hmac+hashlib presigner;
  no heavy dependency for a transport feature (confirmed Q6).
- **Direct mapping first, search later** → Phase 1 is fully functional for
  catalog → collection → item → asset → pixel reads; search is Phase 3.
- **`readdir_with_offset`** for item/search dirs → correct large-directory
  behavior per mfusepy docs.
- **Injected, thread-safe caches, no globals** → AGENTS.md compliance; safe
  under multithreaded libfuse.
- **Synchronous httpx2 first** → KISS; async only if profiling demands.

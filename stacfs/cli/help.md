# stacfs

stacfs shows STAC catalogs as a read-only directory tree.
Each catalog is a provider directory at the top level.

## Layout

```
/.stac/config.json           settings, without secrets
/.stac/providers.json        providers, their targets, and their status
/.stac/errors.log            the last 100 errors: time, path, reason
/{provider}/catalog.json     the root document
/{provider}/conformance.txt  API providers: one conformance class per line
/{provider}/{coll}/collection.json
/{provider}/{coll}/summaries/{key}
/{provider}/{coll}/assets/{key}/
/{provider}/{coll}/{id}/item.json
/{provider}/{coll}/{id}/properties/{key}
/{provider}/{coll}/{id}/{name}.{ext}     asset data, for example B04.tif
/{provider}/{coll}/{id}/assets/{key}/    asset.json, href, type, roles.json,
                                         size, access, data.{ext}
```

A collection directory lists the items of the first page.
Read asset data through the mount, for example with GDAL or rasterio on `/{provider}/{coll}/{id}/B04.tif`.
Window reads fetch only the bytes they need.

## Pages

Every directory that lists items shows one page of them:

```
{dir}/@page/0001/     the first page; the directory itself lists the same items
{dir}/@page/0002/     page 2, reached through the server's next links
{dir}/@next           symlink to the next page, when there is one
{dir}/@prev           symlink to the previous page, from page 2 on
```

Page names have exactly 4 digits.
Page `n` is reached by walking from the last reached page, one request per page.
One lookup walks at most 100 pages (`max_page_walk`); a further page fails with EIO, and a repeated lookup continues from where the walk stopped.
Prefer `@next`, or a narrower query, to a jump to a far page.

## Queries

A directory name that starts with `?q=` or `?search=` is a query.
It is not listed; open it by its name.
Below the root it searches all providers, below a provider all its collections, and below a collection that collection.

```
cd /mnt/stac/earth_search/sentinel-2-l2a
cat '?q=summer:bbox=13.2,52.4,13.6,52.6&datetime=2024-06-01..2024-08-31&eo:cloud_cover@lt=20&sortby=+eo:cloud_cover&limit=10/results.tsv'
ls '/mnt/stac/earth_search/?q=collections=sentinel-2-l2a&datetime=2024-06-01..2024-06-02/'
ls '/mnt/stac/?q=bbox=13.2,52.4,13.6,52.6&limit=5/'
```

Always quote query paths in the shell.
zsh refuses an unquoted word with `?` before stacfs sees it, and an unquoted `&` ends the command.
Python, GDAL, and rasterio take the path as given.

Constraints are joined with `&`; their order does not matter.

| Constraint | Meaning | Example |
| -- | -- | -- |
| `bbox=w,s,e,n` | bounding box | `bbox=13.2,52.4,13.6,52.6` |
| `datetime=a..b` | interval; `a..` and `..b` are open; one value is an instant | `datetime=2024-06-01..2024-08-31` |
| `collections=a,b` | collections; root and provider queries only | `collections=sentinel-2-l2a` |
| `ids=a,b` | item IDs | `ids=S2A_1,S2B_2` |
| `{prop}@{op}={value}` | comparison; `op` is `eq ne lt le gt ge in` | `eo:cloud_cover@lt=20` |
| `sortby=+p,-q` | sort order | `sortby=+eo:cloud_cover` |
| `limit=N` | at most N items | `limit=10` |
| `filter={cql2-text}` | CQL2 text, percent-encoded | `filter=platform%3D%27sentinel-2a%27` |

- Write `/` in a value as `%2F` and `&` as `%26`.
- A value that is valid JSON is a JSON value: `20` is a number, `sentinel-2a` and `0042` are strings, `%220042%22` is the string `0042`.
- `summer:` before the constraints is an optional label.
  The text before the first `:` is a label when it is a plain word, so `?q=eo:cloud_cover@lt=20` has the label `eo`.
  Start with `:` instead: `?q=:eo:cloud_cover@lt=20`.
- A query in a query adds its constraints: `?q=limit=5/?q=platform@eq=sentinel-2a` equals `?q=limit=5&platform@eq=sentinel-2a`.
  Use this when one name would be longer than 255 bytes.
- An unknown key or a bad value gives ENOENT, and `/.stac/errors.log` says why.

A query directory holds the matching items, their pages, and these files:

| File | Content |
| -- | -- |
| `filter.json` | the effective filter as a STAC item-search body |
| `status.json` | state (`pending`, `ok`, `partial`, `error`), label, filter, warnings, error |
| `count.txt` | the number of matches, or `unknown` |
| `context.json` | matched, returned, limit, and whether the result files are cut |
| `results.tsv` | one row per item in the server's order: rank, provider, collection, id, datetime, and common properties |
| `results.geojson` | the items as a FeatureCollection |

The search runs at the first read of `count.txt`, `context.json`, or `results.*`, or at the first listing of the items.
The result is a snapshot; after 5 minutes without access (`result_ttl_seconds`), the next access searches again.
Without `limit`, the result files hold the first 100 items (`default_limit`); with it, at most 1000 (`max_result_items`).

A root query searches each provider.
The same acquisition can appear under several providers with different item IDs.
Use `collections=` or a query below one provider when one copy is enough.

## Written filters

A query with a label and no constraints holds a filter that you write:

```
mkdir '/mnt/stac/earth_search/?q=mine'
echo '{"collections": ["sentinel-2-l2a"], "intersects": {"type": "Point", "coordinates": [13.4, 52.5]}, "limit": 5}' > '/mnt/stac/earth_search/?q=mine/filter.json'
cat '/mnt/stac/earth_search/?q=mine/results.tsv'
rmdir '/mnt/stac/earth_search/?q=mine'
```

- The body is a STAC item-search body, at most 1 MiB; it can use fields that the path form cannot, such as `intersects`.
- Write it with `>`, `tee`, or a program that writes the file in place.
  Editors that save through a temporary file and a rename do not work.
- Invalid JSON fails at `close`; `status.json` gives the reason.
- Written filters last until `rmdir` or unmount.

## Names

Names from catalog data are percent-encoded: `%`, `/`, a leading `.`, `?`, or `@`.
For example, the collection `a/b` is the directory `a%2Fb`.
Colons stay, so `properties/eo:cloud_cover` is a plain file.
A name longer than 255 bytes is shortened and works only after it was listed.

## Errors

| errno | Meaning |
| -- | -- |
| ENOENT | unknown path or object |
| EACCES | the server refused the request, or a login is missing |
| EIO | the server failed, or an internal error; see `/.stac/errors.log` |
| EROFS | the tree is read-only |

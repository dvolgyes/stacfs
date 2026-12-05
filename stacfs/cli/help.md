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

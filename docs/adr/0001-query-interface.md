# ADR-0001: Path-encoded queries and `query.json`

- **Status:** Accepted, 2026-12-05; path syntax superseded by [ADR-0002](0002-query-directories.md), 2026-12-05
- **Decider:** project owner
- **Update, 2026-12-06:** `/llms.txt` replaced `/.stac/help.md` as the guide in the mount; the decision is unchanged.

## Context

The original design accepted queries only through a stateful lifecycle: `mkdir search/{name}`, write `query.json`, then read results.
A design review found these problems with that lifecycle:

- It required the mount to accept writes, but the code mounted with `ro=True`, which makes the kernel refuse all writes before any callback runs.
- Common write patterns fail: re-writing an existing file opens it with `O_TRUNC` (truncate was `EROFS`), and editors save through `rename` (also `EROFS`).
- Errors returned from `flush` are often invisible, because many shells ignore errors from `close()`.
- Query state lived only in memory: named entries collide between agents, grow without bound, and disappear at unmount.

Agents learn the query interface from `help.md` and examples.
Once agents and scripts depend on it, changing it is costly.

## Decision

stacfs accepts queries in two forms that resolve to the same result set:

1. **Path form:** `{scope}/q/{key=value}/…/`, one constraint per segment, for example `q/bbox=13.2,52.4,13.6,52.6/eo:cloud_cover@lt=20/`.
   It is stateless.
2. **`query.json` form:** `{scope}/search/{name}/query.json` with a STAC item-search body.
   It covers queries that do not fit a path (`intersects`, long CQL2, `fields`).

Both forms canonicalize to one `Query`; equal canonical queries share one result set.
Errors are reported in `status.json` in every result-set directory.
The mount uses `ro=False`; every mutation outside `search/{name}/` returns `EROFS`.

## Consequences

- Most queries need no writes, no state, and no cleanup, and they survive remounts.
- Path queries can be shared and cached by path.
- A write surface remains for `query.json`, so `ro=False` and explicit `EROFS` checks are required.
- Two forms must stay consistent; tests assert equal canonical keys for equivalent queries.
- Path length limits (255 bytes per segment, 4096 per path) bound the path form.
- Editors that save by `rename` cannot write `query.json`.

## Alternatives Considered

- **`query.json` only (original design):** rejected for the problems listed in Context.
- **Path form only:** allows `ro=True`, but cannot express geometry, long CQL2, or `fields`.
- **Content-addressed write (write a query, receive a hash directory):** stateless results, but still needs a write surface and gives agents opaque names.

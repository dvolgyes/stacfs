# ADR-0002: Query directories `?q=` and `?search=` at every level

- **Status:** Accepted, 2026-12-05
- **Decider:** project owner
- **Update, 2026-12-06:** `/llms.txt` replaced `/.stac/help.md` as the guide in the mount; the decision is unchanged.
- **Supersedes:** the path syntax of [ADR-0001](0001-query-interface.md) (`q/…` and `search/{name}/query.json`).
  The decision of ADR-0001 to accept a stateless path form and a written JSON form stays in force.

## Context

ADR-0001 put queries below fixed directories: `{scope}/q/{key=value}/…/` and `{scope}/search/{name}/query.json`.
The namespace now has providers at the top level (`/{provider}/{coll}/{id}/`) and no fixed `collections/` or `items/` levels (D23, D24).
The project owner asked for these properties:

- A filter at any level applies to everything below it, including a filter at the root that applies to every provider.
- A query is a path prefix `?q=…`, not an extra `q/` level.
- `?q=` and `?search=` are aliases, and the directory keeps the spelling that the user typed.
- A query can have a readable name, `?q=NAME:…`.
- Each query directory shows its filter as `filter.json`.

Agents learn the syntax from `help.md` and examples.
Once agents and scripts depend on it, a change is costly.

## Decision

1. A query segment `?q=[NAME:]EXPR` or `?search=[NAME:]EXPR` can appear at the root, provider, and collection levels, and in other query segments.
   `EXPR` is a list of constraints separated by `&`.
2. The effective filter of a path is the AND of all its query segments (DESIGN.md §6.5).
   Below a query segment, the provider, collection, and item structure repeats as a filtered view; items are symlinks to their canonical paths.
3. `?q=` and `?search=` give the same result set.
   The directory is never renamed, redirected, or linked to the other spelling.
4. `NAME` does not change the result set.
   The text before the first `:` is a name when it matches `[A-Za-z0-9_-]{1,64}`.
   A query without a name whose first constraint is a prefixed property starts with `:` (`?q=:eo:cloud_cover@lt=20`).
5. Every query directory has `filter.json`: read-only with the effective filter for the path form, writable for a name-only segment (`?q=NAME`).
6. `mkdir` on a query segment registers it, so that its parent lists it; other query directories resolve but are not listed.

## Consequences

- Query segments contain `?`, and usually `&`, so shells need quotes.
  zsh refuses an unquoted word with `?` that matches no listed name before the request reaches stacfs; bash passes it unchanged (observed 2026-12-05).
  An unquoted `&` ends a shell command.
  `help.md` must show quoted examples.
- One query segment is limited to 255 bytes.
  Longer queries use nested segments (`?q=A/?q=B`, equal to `?q=A&B`) or a written `filter.json`.
- `NAME:` conflicts with prefixed STAC property names such as `eo:cloud_cover`; `status.json` shows the parse, so a misread is visible.
- Root and provider views list children without a request, because collections are selected only by `collections` and extent (D28).
  A listed collection can therefore have no matching items.
- Two spellings of one query exist as two directories with one shared result set; tests must assert equal canonical keys.
- Item IDs that start with `?q=` or `?search=` need percent-encoding (`encode` encodes a leading `?`).
- Registrations of listed query directories and written filters are in memory, bounded by `max_query_dirs`, and lost at unmount.

## Alternatives Considered

- **`q/` and `search/{name}/` from ADR-0001:** rejected; the owner asked for prefix syntax without an extra level, and the fixed directories do not compose across levels.
- **One constraint per segment (`?q=bbox=…/?q=datetime=…`) only:** valid and supported through nesting, but long for common queries; `&` keeps a typical query in one segment.
- **A separator without shell meaning instead of `&` (for example `;` or `,`):** `;` also ends a shell command, and `,` already separates list values (`bbox`, `collections`).
- **`::` as the name separator:** avoids the conflict with prefixed properties, at the cost of a less familiar spelling; rejected by the owner in favor of `:` with the rule of item 4.
- **Redirect or symlink from `?search=` to `?q=`:** rejected; the owner asked that the directory keep the spelling typed.

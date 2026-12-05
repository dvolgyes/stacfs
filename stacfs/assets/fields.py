"""Field names of a rename template, checked when the rules load (§8.1)."""

from string import Formatter

from stacfs.invalid import Invalid


def fields(template: str) -> frozenset[str] | Invalid:
    """Return the field names of ``template``.

    A field must be a plain identifier without conversion or format spec;
    ``{x.y}``, ``{x[0]}``, ``{}``, and ``{x!r}`` are refused.
    """
    found: set[str] = set()
    try:
        parsed = list(Formatter().parse(template))
    except ValueError as err:
        return Invalid(f"name template {template!r}: {err}")
    for _, field, spec, conversion in parsed:
        if field is None:
            continue
        if not field.isidentifier() or spec or conversion:
            return Invalid(
                f"name template {template!r}: field {{{field}}} is not a plain name"
            )
        found.add(field)
    return frozenset(found)

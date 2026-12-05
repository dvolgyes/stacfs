"""The CDSE account from options, the environment, and ``.env`` files (D30)."""

from collections.abc import Mapping

from stacfs.auth.account import Account
from stacfs.invalid import Invalid

USER, PASSWORD = "CDSE_USERNAME", "CDSE_PASSWORD"  # pragma: allowlist secret


def account(
    user: str | None,
    password: str | None,
    sources: tuple[Mapping[str, str | None], ...],
) -> Account | Invalid | None:
    """Return the account, per value from the first source that has it.

    Args:
        user: ``--cdse-user``, if given.
        password: ``--cdse-pass``, if given.
        sources: The environment, then ``.env.local``, then ``.env``; empty
            values count as missing.

    Returns:
        The account; ``None`` when neither value is found; ``Invalid`` naming
        the missing option when only one is found.
    """
    found_user = _first(USER, user, sources)
    found_pass = _first(PASSWORD, password, sources)
    if found_user and found_pass:
        return Account(found_user, found_pass)
    if found_user:
        return Invalid(f"CDSE password missing: give --cdse-pass or {PASSWORD}")
    if found_pass:
        return Invalid(f"CDSE username missing: give --cdse-user or {USER}")
    return None


def _first(
    name: str, given: str | None, sources: tuple[Mapping[str, str | None], ...]
) -> str | None:
    return given or next((v for s in sources if (v := s.get(name))), None)

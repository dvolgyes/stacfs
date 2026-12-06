"""A provider named on the command line or in the config (§3.1)."""

from dataclasses import dataclass

from stacfs.invalid import Invalid
from stacfs.names.encode import encode
from stacfs.paths.reserved import LLMS


@dataclass(frozen=True)
class Mapped:
    """A provider from ``--map NAME=TARGET`` or the ``providers`` list.

    :ivar name: The directory name.
    :ivar target: A URL or local path of the root document.
    """

    name: str
    target: str

    @classmethod
    def parse(cls, name: str, target: str) -> "Mapped | Invalid":
        """Return the provider, or why its name or target is refused.

        Args:
            name: The directory name; must be unchanged by ``encode``, not
                start with ``.``, ``?``, or ``@``, and not be ``llms.txt``.
            target: The root document.

        Returns:
            The provider or the refusal.
        """
        if not name or encode(name) != name or name[0] in ".?@":
            return Invalid(f"provider name {name!r} is not a plain file name")
        if name == LLMS:
            return Invalid(f"provider name {name!r} is reserved")
        if not target:
            return Invalid(f"provider {name}: empty target")
        return cls(name, target)

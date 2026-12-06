"""What takes a whole object body that a request got without asking for it (§8.2, §9.4).

It takes the URL, the body chunks, and the declared length, if any.
Reading the body to its end lets the pool keep the connection.
"""

from collections.abc import Callable, Iterable

type Spill = Callable[[str, Iterable[bytes], int | None], None]

"""What a download writes to (§8, D34).

A sink takes the next bytes and returns how many it took; taking fewer
than it is given ends the download.
"""

from collections.abc import Callable

type Sink = Callable[[bytes], int]

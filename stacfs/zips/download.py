"""How the zip cache streams a zip (D34).

A download writes the bytes of a window of a URL to a sink and returns
the bytes it took.
"""

from collections.abc import Callable

from stacfs.net.sink import Sink
from stacfs.net.window import Window

type Download = Callable[[str, Sink, Window], int]

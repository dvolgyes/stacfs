"""The worker and cache status of one zip (D34)."""

from dataclasses import dataclass


@dataclass
class Status:
    """What the zip cache knows of one zip beyond its members.

    :ivar trouble: Why the latest wanted members could not be served.
    :ivar generation: Increases when the waiting reads must fail.
    :ivar running: Whether a worker extracts the zip.
    :ivar dropped: Whether the zip cache dropped the zip.
    :ivar last: Monotonic seconds of the latest open or read.
    """

    trouble: str = ""
    generation: int = 0
    running: bool = False
    dropped: bool = False
    last: float = 0.0

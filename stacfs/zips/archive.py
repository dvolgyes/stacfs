"""The extraction state of one zip (D34)."""

from collections import Counter
from dataclasses import dataclass, field

from stacfs.zips.member import Member
from stacfs.zips.origin import Origin
from stacfs.zips.status import Status


@dataclass(eq=False)
class Archive:
    """The extraction state of one zip; the zip cache lock guards it.

    :ivar origin: The zip and the directory of its extracted members.
    :ivar done: Members complete and checked, with a file in the directory.
    :ivar failed: Members that failed a check, with the reason.
    :ivar wanted: Members that open or read asked for, the latest last.
    :ivar pins: Open handles per member.
    :ivar cursor: Zip offset where the latest stream ended.
    :ivar status: The worker and cache status.
    """

    origin: Origin
    done: set[int] = field(default_factory=set)
    failed: dict[int, str] = field(default_factory=dict)
    wanted: dict[int, Member] = field(default_factory=dict)
    pins: Counter[int] = field(default_factory=Counter)
    cursor: int = 0
    status: Status = field(default_factory=Status)

    def fail(self, trouble: str) -> None:
        """Fail the waiting reads with ``trouble`` and forget the wanted members."""
        self.status.trouble = trouble
        self.status.generation += 1
        self.wanted.clear()

    def want(self, member: Member) -> bool:
        """Ask for ``member``; return whether it is still to be extracted."""
        if member.index in self.done or member.index in self.failed:
            return False
        self.wanted.pop(member.index, None)
        self.wanted[member.index] = member
        return True

    def start(self) -> Member | None:
        """Return where the next stream starts.

        The latest wanted member comes first; else the first member at or
        after the cursor that is not complete, wrapping to the first one.
        """
        if self.wanted:
            return next(reversed(self.wanted.values()))
        open_ = [m for m in self.origin.order if self._open(m)]
        return next((m for m in open_ if m.offset >= self.cursor), None) or next(
            iter(open_), None
        )

    def ahead(self, pos: int, jump: int) -> Member | None:
        """Return the member to extract next at ``pos``; ``None`` ends the stream.

        The stream ends when a wanted member lies behind ``pos`` or more than
        ``jump`` bytes ahead, and when the next member that is not complete
        lies more than ``jump`` bytes ahead.
        """
        self.cursor = pos
        target = next(reversed(self.wanted.values()), None)
        if self.status.dropped or (target and not pos <= target.offset <= pos + jump):
            return None
        found = next(
            (m for m in self.origin.order if m.offset >= pos and self._open(m)), None
        )
        return found if found and found.offset - pos <= jump else None

    def keeps(self, member: Member, pos: int, jump: int) -> bool:
        """Return whether the stream goes on with ``member`` at ``pos``.

        A wanted member always goes on; another one stops when a wanted
        member lies behind ``pos`` or more than ``jump`` bytes ahead.
        """
        if self.status.dropped:
            return False
        target = next(reversed(self.wanted.values()), None)
        return (
            member.index in self.wanted
            or target is None
            or pos <= target.offset <= pos + jump
        )

    def _open(self, member: Member) -> bool:
        return member.index not in self.done and member.index not in self.failed

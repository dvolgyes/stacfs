"""A sink that extracts members from a stream of zip bytes (D34)."""

from typing import IO

from stacfs.invalid import Invalid
from stacfs.zips.decoder import Decoder
from stacfs.zips.header import FIXED, mismatch
from stacfs.zips.member import Member
from stacfs.zips.plan import Plan


class Unpacker:
    """Extracts the members that ``plan`` asks for as the zip bytes pass.

    Between members it skips bytes. At a member it takes the output from
    ``plan``, collects and checks the local header, then decodes the member
    data into the output. ``write`` takes fewer bytes than given when
    ``plan`` ends the stream; the fetcher then closes the request.

    :ivar _plan: The engine side of the stream.
    :ivar _pos: Zip offset of the next byte.
    :ivar _member: The member being extracted, or ``None`` between members.
    :ivar _out: The output of ``_member``.
    :ivar _head: The local header bytes collected so far.
    :ivar _left: Member data bytes still to come.
    :ivar _decoder: Decodes the member data, once the header passed.
    """

    _plan: Plan
    _pos: int
    _member: Member | None
    _out: IO[bytes] | None
    _head: bytearray
    _left: int
    _decoder: Decoder | None

    def __init__(self, plan: Plan, pos: int) -> None:
        """Start at zip offset ``pos``.

        Args:
            plan: The engine side of the stream.
            pos: Zip offset of the first byte.
        """
        self._plan, self._pos = plan, pos
        self._member, self._out, self._decoder = None, None, None
        self._head, self._left = bytearray(), 0

    def write(self, chunk: bytes) -> int:
        """Consume ``chunk``; return the bytes taken before the stream ends.

        Args:
            chunk: The next bytes of the zip.

        Returns:
            The bytes taken.
        """
        done = 0
        while done < len(chunk):
            step = self._step(chunk[done:] if done else chunk)
            if not step:
                break
            done += step
            self._pos += step
        return done

    def close(self) -> None:
        """End the stream; a member in progress is abandoned."""
        if self._member is not None:
            self._plan.abandon(self._member)
            self._member = None

    def _step(self, chunk: bytes) -> int:
        member, out, decoder = self._member, self._out, self._decoder
        if member is None or out is None:
            return self._skip(chunk)
        if decoder is None:
            return self._header(member, chunk)
        if not self._plan.keep(member, self._pos):
            self.close()
            return 0
        take = min(self._left, len(chunk))
        data = decoder.feed(chunk[:take])
        self._left -= take
        if isinstance(data, Invalid):
            self._finish(data)
            return take
        out.write(data)
        if not self._left:
            self._finish(decoder.check())
        return take

    def _skip(self, chunk: bytes) -> int:
        member = self._plan.next(self._pos)
        if member is None:
            return 0
        if member.offset < self._pos:
            raise ValueError("the plan chose a member behind the stream")
        if member.offset > self._pos:
            return min(member.offset - self._pos, len(chunk))
        out = self._plan.begin(member)
        if out is None:
            return 0
        self._member, self._out, self._decoder = member, out, None
        self._head.clear()
        return self._header(member, chunk)

    def _header(self, member: Member, chunk: bytes) -> int:
        take = min(_need(self._head) - len(self._head), len(chunk))
        self._head += chunk[:take]
        if len(self._head) < _need(self._head):
            return take
        failure = mismatch(bytes(self._head), member)
        if failure is not None:
            self._finish(failure)
            return take
        self._decoder, self._left = Decoder(member), member.data.packed
        if not self._left:
            self._finish(self._decoder.check())
        return take

    def _finish(self, failure: Invalid | None) -> None:
        if self._member is not None:
            self._plan.finish(self._member, failure)
        self._member, self._out, self._decoder = None, None, None


def _need(head: bytearray) -> int:
    if len(head) < FIXED.size:
        return FIXED.size
    *_, name, extra = FIXED.unpack_from(head)
    return FIXED.size + name + extra

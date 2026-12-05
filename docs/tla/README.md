# TLA+ model of the zip cache

`ZipCache.tla` models the concurrency of the zip cache (DESIGN §8.7, D34).
The model includes the readers that open, read, and release zip members, the extraction workers, zip drops, and the byte budget.
TLC checks it.

## Run

The model needs Java 11 or later and `tla2tools.jar` (TLC 2.19 was used).

```sh
cd docs/tla
java -XX:+UseParallelGC -cp tla2tools.jar tlc2.TLC -workers auto -config ZipCache.cfg ZipCache.tla
java -XX:+UseParallelGC -cp tla2tools.jar tlc2.TLC -workers auto -simulate -depth 100 -config Idle.cfg ZipCache.tla
java -XX:+UseParallelGC -cp tla2tools.jar tlc2.TLC -workers auto -config Live.cfg ZipCache.tla
```

| Configuration | Check | Bounds |
| -- | -- | -- |
| `ZipCache.cfg` | Safety invariants and deadlock freedom; exhaustive, with reader symmetry | 2 readers, 2 URLs, 2 members, count 1, cache 2, jump 1, retries 0, no idle drops |
| `Idle.cfg` | The same, with idle drops; random simulation, because the exhaustive state space is too large | 3 readers, 2 URLs, 1 member, count 2, cache 2 |
| `Live.cfg` | `ReadsEnd` (every read ends) and `Quiet` (eventually no worker runs), and deadlock freedom; exhaustive | 2 readers, 2 URLs, 1 member, count 1, cache 1 |

Results on 2026-12-06, after the fixes below (16 cores, 8 workers):

| Configuration | Result |
| -- | -- |
| `ZipCache.cfg` | No error; 9,283,709 distinct states; 2 min 11 s |
| `Idle.cfg` | No error in 5 min of simulation (63.6 M states); before the fix, the deadlock appeared after 213,388 states (16 s) |
| `Live.cfg` | No error; 435,415 distinct states, depth 39; 6 min 6 s |

A mutation check shows that the liveness check can fail.
With the notify removed from `Finish`, `Live.cfg` reports a deadlock, and with `-deadlock` a `ReadsEnd` violation.
Larger bounds (3 readers in `ZipCache.cfg`, 2 members in `Live.cfg`) did not finish in 15 min.

## Invariants and properties

| Name | Meaning |
| -- | -- |
| `UsedExact` | The byte budget equals the complete members plus the open `.part` files, so no reservation leaks. |
| `UsedBounded` | The budget never goes above the cache limit. |
| `ServeChecked` | A read serves only a complete member, whose CRC was checked. |
| `OneWorker` | A zip has a worker exactly when `running` is set. |
| `WantedOpen` | A requested member is neither complete nor failed. |
| `DroppedKeepsPinned` | A dropped zip keeps only the complete members that an open handle pins. |
| `PartOwned` | A `.part` file belongs to the member that its worker writes. |
| `LiveBound` | At most `count` zips are live. |
| `ReadsEnd` | Every reader ends: it serves its member or fails; a lost wakeup violates this. |
| `Quiet` | Eventually no worker runs. |
| Deadlock | TLC reports a state without a next step, other than the end state. |

## Actions and code

One `threading.Condition` guards all the state, so each action is one critical section of the code.

| Action | Code |
| -- | -- |
| `Hold` | `ZipCache.hold` with `Space.get` (`stacfs/zips/cache.py`, `stacfs/zips/space.py`) |
| `ReadStart`, `ReadWake` | `ZipCache.read`: the first check, and each check after a wakeup |
| `Serve` | `ZipCache.read`: the read of the member file, outside the lock |
| `Release` | `ZipCache.release` |
| `First` | `ZipCache._first` |
| `Next` | `Stream.next` with `Archive.ahead` (`stacfs/zips/stream.py`, `stacfs/zips/archive.py`) |
| `Begin`, `BeginFails` | `Stream.begin` with `Space.reserve`; `BeginFails` is an `OSError` when the `.part` file is created |
| `Data`, `WriteFails` | `Stream.keep` with `Archive.keeps`, and `Stream.abandon`; `WriteFails` is an `OSError` when the `.part` file is written |
| `Finish` | `Stream.finish`; a CRC failure is the choice `ok = FALSE` |
| `Broken` | A failed download (`StacError` from the transport) |
| `After` | The end of one stream in `ZipCache._streams`: `sink.close()` and the retry count |
| `Tick` | The clock passes `zip_idle_seconds` for one zip |

A `notify_all` is `Wake`: every reader in `wait` moves to `woken`.
A reader in `wait` moves only through `Wake`, so a missing notify shows as a deadlock or a `ReadsEnd` violation.

## Abstractions

- Every member has size 1, and its offset is its index, so the cache limit counts members.
- The eviction in `Begin` removes any set of evictable members of the right size.
  The code removes them in LRU order, other zips first.
  The model allows more orders than the code, so a safety result covers the code order.
- `Data` makes one keep decision per member, at any time between `Begin` and `Finish`.
  The code decides at each chunk; the last decision is the one that counts, and the model can take it at any interleaving point.
- `Broken`, `WriteFails`, `BeginFails`, `Tick`, and CRC failures can occur at any time and have no fairness.
  The liveness properties hold in spite of them.
- `Tick` marks any live zip as idle at any time; a read or an open of the zip clears the mark.
  This allows more drops than the real clock does.
- The model leaves out `ZipCache.close`, a zip of the same URL with another size, and the spurious wakeups of the condition (they add only checks).

## Findings

TLC found two defects in the code; both are fixed (commit a0fbba2), with regression tests in `tests/zips/cache_test.py`.

1. **Leaked bytes.**
   `Stream.begin` reserved the bytes of a member before it created the `.part` file.
   When the creation failed (`EACCES`, `EMFILE`), nothing returned the reservation, and the budget stayed smaller until unmount.
   TLC trace: 7 states to a `UsedExact` violation (`Hold`, `ReadStart`, `Hold`, `First`, `Next`, `BeginFails`).
   The fix creates the file first and reserves after; a member that does not fit removes the file again.
2. **Lost wakeup.**
   `ZipCache.hold` can drop idle zips, but it did not notify.
   A read that waited on a dropped zip whose worker had stopped waited forever.
   TLC trace (random simulation): 25 states to a deadlock; reader 3 waits on zip 1, reader 1 opens the existing zip 2, and that drops zip 1.
   The fix notifies the waiting reads when the open dropped a zip.

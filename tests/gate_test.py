"""Host request slots: normal requests go before background ones (§9.4)."""

import threading
import time

from stacfs.net.gate import Gate


def enter(
    gate: Gate, order: list[str], name: str, *, background: bool
) -> threading.Thread:
    def run() -> None:
        with gate.held(background=background):
            order.append(name)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def wait_for(gate: Gate, waiting: int) -> None:
    deadline = time.monotonic() + 5
    while gate.waiting() < waiting:
        assert time.monotonic() < deadline
        time.sleep(0.001)


def test_a_waiting_read_goes_before_a_waiting_background_job() -> None:
    gate = Gate(1)
    order: list[str] = []
    with gate.held():
        first = enter(gate, order, "background", background=True)
        wait_for(gate, 1)
        second = enter(gate, order, "read", background=False)
        wait_for(gate, 2)
    first.join(5)
    second.join(5)
    assert order == ["read", "background"]


def test_background_jobs_use_free_slots() -> None:
    gate = Gate(2)
    order: list[str] = []
    with gate.held():
        enter(gate, order, "background", background=True).join(5)
    assert order == ["background"]


def test_slots_bound_the_requests_at_once() -> None:
    gate = Gate(2)
    inside: list[int] = []
    lock = threading.Lock()
    count = [0]

    def run(background: bool) -> None:
        with gate.held(background=background):
            with lock:
                count[0] += 1
                inside.append(count[0])
            time.sleep(0.005)
            with lock:
                count[0] -= 1

    threads = [threading.Thread(target=run, args=(i % 2 == 0,)) for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert len(inside) == 12
    assert max(inside) == 2

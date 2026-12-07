"""Fixtures shared by the test modules."""

from collections.abc import Iterator

import pytest
from loguru import logger


@pytest.fixture
def records() -> Iterator[list[tuple[str, str]]]:
    """Collect the level and text of each log line from DEBUG on."""
    found: list[tuple[str, str]] = []
    sink = logger.add(
        lambda m: found.append((m.record["level"].name, m.record["message"])),
        level="DEBUG",
    )
    yield found
    logger.remove(sink)

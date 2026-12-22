from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from fernrec.store import Store
from fernrec.synth import SynthConfig, SynthDataset, generate


@pytest.fixture(scope="session")
def ds() -> SynthDataset:
    """Default synthetic dataset (seed 7). Treat as read-only."""
    return generate(SynthConfig(seed=7))


@pytest.fixture(scope="session")
def ds_holdout() -> SynthDataset:
    """A different seed, for checking that thresholds chosen on seed 7 generalise."""
    return generate(SynthConfig(seed=11, months=8))


@pytest.fixture
def open_store() -> Iterator[Callable[..., Store]]:
    """Opens stores and closes them all when the test ends, even if it fails."""
    opened: list[Store] = []

    def open_(path: Path | str = ":memory:") -> Store:
        opened.append(Store(path))
        return opened[-1]

    yield open_
    for store in opened:
        store.close()

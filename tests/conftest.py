from __future__ import annotations

import pytest

from fernrec.synth import SynthConfig, SynthDataset, generate


@pytest.fixture(scope="session")
def ds() -> SynthDataset:
    """Default synthetic dataset (seed 7). Treat as read-only."""
    return generate(SynthConfig(seed=7))


@pytest.fixture(scope="session")
def ds_holdout() -> SynthDataset:
    """A different seed, for checking that thresholds chosen on seed 7 generalise."""
    return generate(SynthConfig(seed=11, months=8))

"""Shared pytest configuration."""
from __future__ import annotations

import os

from hypothesis import settings

# Property tests run derandomized by default so every run checks the same
# examples. Set HYPOTHESIS_PROFILE=explore for a longer randomized search.
settings.register_profile("ci", derandomize=True, database=None, deadline=None, max_examples=50)
settings.register_profile("explore", deadline=None, max_examples=1000)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "ci"))

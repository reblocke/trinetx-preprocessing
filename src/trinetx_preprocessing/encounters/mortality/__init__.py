"""Explicit read-only access to versioned mortality outcome companions."""

from .reader import join_mortality_v2, open_mortality_v2
from .v3_reader import join_mortality_v3, open_mortality_v3

__all__ = [
    "join_mortality_v2",
    "join_mortality_v3",
    "open_mortality_v2",
    "open_mortality_v3",
]

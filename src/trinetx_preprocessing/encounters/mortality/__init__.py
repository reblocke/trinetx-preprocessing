"""Explicit read-only access to versioned mortality outcome companions."""

from .reader import join_mortality_v2, open_mortality_v2

__all__ = ["join_mortality_v2", "open_mortality_v2"]

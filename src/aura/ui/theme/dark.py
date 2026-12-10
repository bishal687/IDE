"""Backward-compatible dark stylesheet export.

The real theme system lives in :mod:`aura.ui.theme.tokens`. This module stays
so existing imports (and the screenshot helper) keep working.
"""
from __future__ import annotations

from aura.ui.theme.tokens import build_qss

DARK_QSS = build_qss("dark")

__all__ = ["DARK_QSS"]

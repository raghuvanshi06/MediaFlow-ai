"""Explicit markers for documented endpoints whose phase has not landed.

An unbuilt route returns 501 with the phase that will implement it, so it can
never be mistaken for a bug or quietly return an empty success.
"""

from __future__ import annotations

from typing import NoReturn

from mediaflow.core.errors import NotImplementedYetError


def phase_pending(feature: str, phase: str) -> NoReturn:
    raise NotImplementedYetError(
        f"{feature} is not implemented yet. Scheduled for {phase}.",
        details={"feature": feature, "phase": phase},
    )

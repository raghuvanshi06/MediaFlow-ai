"""Deterministic opportunity scoring.

The authoritative source for every opportunity number in the system. No model
is called on any path in this module; the Phase 5 opportunity agent stays
advisory and its output lives beside these values, never inside them.
"""

from mediaflow.modules.opportunity.engine import (
    Band,
    ChannelBaselines,
    CompetitionBand,
    OpportunityEngine,
    OpportunityScore,
)
from mediaflow.modules.opportunity.features import StoryFeatures, StorySignals, extract
from mediaflow.modules.opportunity.profile import DEFAULT_PROFILE, ScoringProfile
from mediaflow.modules.opportunity.repository import OpportunityRepository
from mediaflow.modules.opportunity.service import OpportunityService

__all__ = [
    "DEFAULT_PROFILE",
    "Band",
    "ChannelBaselines",
    "CompetitionBand",
    "OpportunityEngine",
    "OpportunityRepository",
    "OpportunityScore",
    "OpportunityService",
    "ScoringProfile",
    "StoryFeatures",
    "StorySignals",
    "extract",
]

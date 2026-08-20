"""Pydantic input and output contracts, one module per agent."""

from mediaflow.agents.schemas.opportunity import OpportunityInput, OpportunityOutput
from mediaflow.agents.schemas.research import ResearchInput, ResearchOutput
from mediaflow.agents.schemas.script import ScriptInput, ScriptOutput
from mediaflow.agents.schemas.seo import SEOInput, SEOOutput
from mediaflow.agents.schemas.thumbnail import ThumbnailInput, ThumbnailOutput
from mediaflow.agents.schemas.upload_recommendation import (
    UploadRecommendationInput,
    UploadRecommendationOutput,
)

__all__ = [
    "OpportunityInput",
    "OpportunityOutput",
    "ResearchInput",
    "ResearchOutput",
    "SEOInput",
    "SEOOutput",
    "ScriptInput",
    "ScriptOutput",
    "ThumbnailInput",
    "ThumbnailOutput",
    "UploadRecommendationInput",
    "UploadRecommendationOutput",
]

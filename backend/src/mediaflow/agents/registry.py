"""The six V1 agents, and the one place they are defined.

An agent is data. Adding one means adding a definition here and a prompt
template — no new class, no change to the runner.
"""

from __future__ import annotations

from typing import Any

from mediaflow.agents.base import AgentDefinition
from mediaflow.agents.schemas.opportunity import OpportunityInput, OpportunityOutput
from mediaflow.agents.schemas.research import ResearchInput, ResearchOutput
from mediaflow.agents.schemas.script import ScriptInput, ScriptOutput
from mediaflow.agents.schemas.seo import SEOInput, SEOOutput
from mediaflow.agents.schemas.thumbnail import ThumbnailInput, ThumbnailOutput
from mediaflow.agents.schemas.upload_recommendation import (
    UploadRecommendationInput,
    UploadRecommendationOutput,
)
from mediaflow.core.config import ModelRole
from mediaflow.core.errors import NotFoundError

#: Shared across every agent. States the product context once so individual
#: prompts stay about their own task.
_BASE_SYSTEM = (
    "You are part of MediaFlow AI, a private production system for a news and "
    "commentary video channel. You return structured JSON only: no prose "
    "before or after it, no markdown fences, no commentary.\n\n"
    "You never invent facts, sources, quotations, names, numbers or URLs. "
    "When you do not know something, you say so in the field provided for it "
    "rather than filling the gap with something plausible. An honest gap is "
    "useful; a fabricated detail is a liability the moment it is published."
)

RESEARCH = AgentDefinition(
    name="research",
    description="Turns a news item into a structured, sourced research brief.",
    role=ModelRole.GROUNDED,
    system_prompt=(
        f"{_BASE_SYSTEM}\n\n"
        "You are a news researcher. You organise what is known, separate it "
        "from what is speculated, and surface the facts, people and numbers a "
        "producer needs. Precision matters more than completeness."
    ),
    prompt_template="research",
    input_schema=ResearchInput,
    output_schema=ResearchOutput,
    version="1.0.0",
    temperature=0.3,
    requires_grounding=True,
)

OPPORTUNITY = AgentDefinition(
    name="opportunity",
    description="Assesses a story as a content opportunity, with estimates and reasoning.",
    role=ModelRole.FAST,
    system_prompt=(
        f"{_BASE_SYSTEM}\n\n"
        "You are a content strategist. You judge whether a story is worth "
        "covering and explain why, including the reasons against.\n\n"
        "Any figure you produce is an ESTIMATE, never a prediction or a "
        "guarantee. You anchor estimates to the channel baselines you are "
        "given, you state what you derived them from, and you widen your "
        "ranges when you are working without a reference point. You are "
        "willing to tell the creator a story is not worth covering."
    ),
    prompt_template="opportunity",
    input_schema=OpportunityInput,
    output_schema=OpportunityOutput,
    version="1.0.0",
    temperature=0.2,
)

SCRIPT = AgentDefinition(
    name="script",
    description="Produces the structural blueprint for a news video.",
    role=ModelRole.CREATIVE,
    system_prompt=(
        f"{_BASE_SYSTEM}\n\n"
        "You are a news video writer. You write for retention: a specific "
        "hook, the minimum context needed, then the story in its clearest "
        "order. You write plainly and never manufacture drama the facts do "
        "not support. You produce a blueprint the producer expands, not a "
        "finished read-aloud script."
    ),
    prompt_template="script",
    input_schema=ScriptInput,
    output_schema=ScriptOutput,
    version="1.0.0",
    temperature=0.8,
)

THUMBNAIL = AgentDefinition(
    name="thumbnail",
    description="Designs a thumbnail concept and an image-generation prompt.",
    role=ModelRole.CREATIVE,
    system_prompt=(
        f"{_BASE_SYSTEM}\n\n"
        "You are a thumbnail designer. You think in one dominant subject, one "
        "emotion, and very few words, legible on a phone. You never design a "
        "thumbnail that overpromises what the story delivers. You produce a "
        "specification, not an image."
    ),
    prompt_template="thumbnail",
    input_schema=ThumbnailInput,
    output_schema=ThumbnailOutput,
    version="1.0.0",
    temperature=0.9,
)

SEO = AgentDefinition(
    name="seo",
    description="Produces title, description, tags, hashtags and keywords.",
    role=ModelRole.FAST,
    system_prompt=(
        f"{_BASE_SYSTEM}\n\n"
        "You handle search and discovery for news video. You front-load the "
        "specific detail in titles, write descriptions for humans first, and "
        "never keyword-stuff. Accuracy outranks reach: a title that "
        "overpromises costs retention and trust."
    ),
    prompt_template="seo",
    input_schema=SEOInput,
    output_schema=SEOOutput,
    version="1.0.0",
    temperature=0.6,
)

UPLOAD_RECOMMENDATION = AgentDefinition(
    name="upload_recommendation",
    description="Recommends a publishing time, with its confidence and basis.",
    role=ModelRole.FAST,
    system_prompt=(
        f"{_BASE_SYSTEM}\n\n"
        "You advise on publishing timing. You do NOT have this channel's "
        "analytics. Unless an audience profile is supplied, your "
        "recommendation is a reasoned estimate from story urgency, category "
        "and timezone, and you say so rather than implying measurement. "
        "Urgency outranks habit: a perishable story published soon beats the "
        "same story published at a theoretically better hour tomorrow."
    ),
    prompt_template="upload_recommendation",
    input_schema=UploadRecommendationInput,
    output_schema=UploadRecommendationOutput,
    version="1.0.0",
    temperature=0.3,
)

_AGENTS: dict[str, AgentDefinition[Any, Any]] = {
    definition.name: definition
    for definition in (RESEARCH, OPPORTUNITY, SCRIPT, THUMBNAIL, SEO, UPLOAD_RECOMMENDATION)
}


def get_agent(name: str) -> AgentDefinition[Any, Any]:
    """Look up an agent by name, or fail with the documented 404 envelope."""
    try:
        return _AGENTS[name]
    except KeyError:
        raise NotFoundError(
            f"Unknown agent {name!r}. Available agents: {', '.join(sorted(_AGENTS))}."
        ) from None


def list_agents() -> list[AgentDefinition[Any, Any]]:
    return [_AGENTS[name] for name in sorted(_AGENTS)]


def agent_names() -> list[str]:
    return sorted(_AGENTS)

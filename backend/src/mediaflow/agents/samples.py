"""Reference outputs, one valid payload per agent.

These are what ``AI_PROVIDER=fake`` serves, so the whole application can be
exercised offline without a key and without spending quota. They live here
rather than in the test suite because they are a production capability that
the tests happen to reuse.

They are also the worked example of each schema: if a payload here stops
validating, the schema changed in a way an agent prompt has to follow.
"""

from __future__ import annotations

from typing import Any

from mediaflow.agents.registry import agent_names
from mediaflow.ai.providers.fake import FakeProvider

VALID_RESEARCH: dict[str, Any] = {
    "headline": "Regulator opens inquiry into chip export licensing",
    "summary": "The regulator has opened a formal inquiry into how export licences were issued.",
    "importance": "It is the first formal review of the licensing regime since it was introduced.",
    "timeline": [
        {"when": "March 2026", "what": "Licensing regime introduced."},
        {"when": "This week", "what": "Formal inquiry opened."},
    ],
    "key_facts": [
        "The inquiry covers licences issued over an 18-month period.",
        "No enforcement action has been announced.",
        "The regulator has not named the companies involved.",
    ],
    "important_people": [
        {"name": "A. Commissioner", "role": "Head of the regulator", "relevance": "Ordered it."}
    ],
    "important_numbers": [
        {"label": "Period reviewed", "value": "18 months", "context": "Covers the full regime."}
    ],
    "viewer_questions": [
        "Which companies are affected?",
        "Could licences be revoked?",
    ],
    "sources": [
        {"title": "Regulator press release", "url": "https://example.test/pr", "supplied": True}
    ],
    "sources_unavailable": False,
    "unresolved_questions": ["When will the inquiry conclude?"],
    "confidence": 72,
}

#: key_facts is empty; the schema requires at least one.
INVALID_RESEARCH: dict[str, Any] = {**VALID_RESEARCH, "key_facts": []}


VALID_OPPORTUNITY: dict[str, Any] = {
    "headline": "Regulator opens inquiry into chip export licensing",
    "opportunity_score": 68.0,
    "subscriber_score": 54.0,
    "urgency": 81.0,
    "confidence": 47.0,
    "action": "cover_soon",
    "upload_window": {
        "starts_in_hours": 2.0,
        "ends_in_hours": 14.0,
        "rationale": "The story is perishable and coverage is still thin.",
    },
    "reasons": [
        {
            "factor": "Coverage saturation",
            "direction": "positive",
            "explanation": "Few outlets have covered the licensing angle.",
        },
        {
            "factor": "Audience familiarity",
            "direction": "negative",
            "explanation": "Export licensing is a niche topic for a general audience.",
        },
    ],
    "predicted_views": {"low": 2000, "expected": 6500, "high": 21000},
    "predicted_subscribers": {"low": 10, "expected": 45, "high": 190},
    "predicted_ctr": 0.052,
    "predicted_watch_time": 138,
    "viral_chance": 12.0,
    "competition_verdict": "low",
    "estimate_basis": (
        "Derived from the supplied channel baselines; bands widened for a niche topic."
    ),
}

#: opportunity_score is outside the 0-100 scale.
INVALID_OPPORTUNITY: dict[str, Any] = {**VALID_OPPORTUNITY, "opportunity_score": 420.0}


def _section(text: str, seconds: int) -> dict[str, Any]:
    return {"text": text, "target_seconds": seconds, "retention_note": "Keeps the thread taut."}


VALID_SCRIPT: dict[str, Any] = {
    "hook": _section("A regulator just opened its first inquiry into its own licensing regime.", 8),
    "context": _section("The regime was introduced 18 months ago to control chip exports.", 25),
    "main_story": _section("The inquiry covers every licence issued since then.", 70),
    "why_it_matters": _section("Licences underpin billions in shipments.", 40),
    "future_impact": _section("Revocation would reshape supply commitments.", 30),
    "cta": _section("Follow for the outcome when the inquiry reports.", 10),
    "estimated_duration_seconds": 183,
    "b_roll_cues": ["Regulator building exterior", "Chip fabrication line"],
    "on_screen_text": ["18 months of licences", "No companies named"],
}

#: A required section is missing entirely.
INVALID_SCRIPT: dict[str, Any] = {k: v for k, v in VALID_SCRIPT.items() if k != "cta"}


VALID_THUMBNAIL: dict[str, Any] = {
    "emotion": "Tension",
    "main_subject": "A single export licence stamped and half-torn, centred.",
    "background": "Dark government-building silhouette, heavily blurred.",
    "text": "LICENCES UNDER REVIEW",
    "style": "High-contrast editorial, hard side lighting.",
    "colors": ["#0B1120", "#F4C542", "#E5E7EB"],
    "ctr_reason": "The torn document signals jeopardy without overstating the story.",
    "image_prompt": "Editorial photo of a torn export licence document, hard side lighting.",
    "composition": "Subject centre-left, text stacked right.",
    "alternates": ["INQUIRY OPENED", "18 MONTHS REVIEWED"],
}

#: Colours must be hex; two entries here are not.
INVALID_THUMBNAIL: dict[str, Any] = {**VALID_THUMBNAIL, "colors": ["navy", "gold"]}


VALID_SEO: dict[str, Any] = {
    "title": "Regulator Opens First Inquiry Into Its Own Chip Export Licences",
    "alternate_titles": ["Every Chip Export Licence Is Now Under Review"],
    "description": (
        "A regulator has opened a formal inquiry into 18 months of chip export licences."
    ),
    "tags": [
        "chip export licences",
        "semiconductor regulation",
        "export controls",
        "trade policy",
        "tech policy news",
    ],
    "hashtags": ["semiconductors", "exportcontrols"],
    "keywords": [
        {"term": "chip export licence inquiry", "intent": "Wants to know what triggered it."},
        {"term": "export control rules", "intent": "Wants to understand the regime."},
    ],
}

#: Duplicate tags, ignoring case, are the classic keyword-stuffing pattern.
INVALID_SEO: dict[str, Any] = {
    **VALID_SEO,
    "tags": [
        "chip export licences",
        "Chip Export Licences",
        "export controls",
        "trade policy",
        "tech policy news",
    ],
}


VALID_UPLOAD: dict[str, Any] = {
    "recommended_time": "Tuesday 18:30 IST",
    "window_start": "Tuesday 17:30 IST",
    "window_end": "Tuesday 20:30 IST",
    "confidence": 45.0,
    "reasons": [
        "The story is perishable, so publishing today outweighs a better slot tomorrow.",
        "Evening slots suit explanatory policy coverage for this timezone.",
    ],
    "alternates": [{"recommended_time": "Wednesday 08:00 IST", "why": "Catches commuters."}],
    "basis": "Estimated from story urgency and timezone. No channel analytics were supplied.",
}

#: The schema requires at least two reasons.
INVALID_UPLOAD: dict[str, Any] = {**VALID_UPLOAD, "reasons": ["Only one reason."]}


VALID_OUTPUTS: dict[str, dict[str, Any]] = {
    "research": VALID_RESEARCH,
    "opportunity": VALID_OPPORTUNITY,
    "script": VALID_SCRIPT,
    "thumbnail": VALID_THUMBNAIL,
    "seo": VALID_SEO,
    "upload_recommendation": VALID_UPLOAD,
}

INVALID_OUTPUTS: dict[str, dict[str, Any]] = {
    "research": INVALID_RESEARCH,
    "opportunity": INVALID_OPPORTUNITY,
    "script": INVALID_SCRIPT,
    "thumbnail": INVALID_THUMBNAIL,
    "seo": INVALID_SEO,
    "upload_recommendation": INVALID_UPLOAD,
}

SAMPLE_OUTPUTS: dict[str, dict[str, Any]] = {
    "research": VALID_RESEARCH,
    "opportunity": VALID_OPPORTUNITY,
    "script": VALID_SCRIPT,
    "thumbnail": VALID_THUMBNAIL,
    "seo": VALID_SEO,
    "upload_recommendation": VALID_UPLOAD,
}


def seed_fake_provider(provider: FakeProvider) -> None:
    """Register a sample output for every registered agent.

    Called at startup when the fake provider is selected. Any agent without a
    sample is left unregistered, and asking for it fails loudly rather than
    returning something empty.
    """
    for name in agent_names():
        payload = SAMPLE_OUTPUTS.get(name)
        if payload is not None:
            provider.set_structured_response(payload, agent_name=name)

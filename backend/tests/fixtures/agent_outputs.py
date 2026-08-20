"""Invalid agent outputs, for exercising the repair loop.

The *valid* payloads live in ``mediaflow.agents.samples`` because they are a
production capability (offline mode) that the tests reuse. Each invalid
variant below breaks a different constraint, so repair is tested against real
schema failures rather than one synthetic case.
"""

from __future__ import annotations

from typing import Any

from mediaflow.agents.samples import (
    SAMPLE_OUTPUTS,
    VALID_OPPORTUNITY,
    VALID_RESEARCH,
    VALID_SCRIPT,
    VALID_SEO,
    VALID_THUMBNAIL,
    VALID_UPLOAD,
)

VALID_OUTPUTS: dict[str, dict[str, Any]] = SAMPLE_OUTPUTS

#: key_facts is empty; the schema requires at least one.
INVALID_RESEARCH: dict[str, Any] = {**VALID_RESEARCH, "key_facts": []}

#: opportunity_score is outside the 0-100 scale.
INVALID_OPPORTUNITY: dict[str, Any] = {**VALID_OPPORTUNITY, "opportunity_score": 420.0}

#: A required section is missing entirely.
INVALID_SCRIPT: dict[str, Any] = {k: v for k, v in VALID_SCRIPT.items() if k != "cta"}

#: Colours must be hex; neither of these is.
INVALID_THUMBNAIL: dict[str, Any] = {**VALID_THUMBNAIL, "colors": ["navy", "gold"]}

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

#: The schema requires at least two reasons.
INVALID_UPLOAD: dict[str, Any] = {**VALID_UPLOAD, "reasons": ["Only one reason."]}

INVALID_OUTPUTS: dict[str, dict[str, Any]] = {
    "research": INVALID_RESEARCH,
    "opportunity": INVALID_OPPORTUNITY,
    "script": INVALID_SCRIPT,
    "thumbnail": INVALID_THUMBNAIL,
    "seo": INVALID_SEO,
    "upload_recommendation": INVALID_UPLOAD,
}

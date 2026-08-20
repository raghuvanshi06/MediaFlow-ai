"""JSON renderer.

Exports the workspace payload itself rather than a flattened rendering, so the
file round-trips: what comes out is what the API serves.
"""

from __future__ import annotations

import json
from typing import Any

from mediaflow import __version__
from mediaflow.core.clock import utcnow
from mediaflow.modules.packages.schemas import WorkspaceResponse


def render(workspace: WorkspaceResponse) -> str:
    payload: dict[str, Any] = {
        "export": {
            "generated_by": "MediaFlow AI",
            "version": __version__,
            "exported_at": utcnow().isoformat(),
            "package_id": workspace.id,
        },
        "package": workspace.model_dump(mode="json"),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

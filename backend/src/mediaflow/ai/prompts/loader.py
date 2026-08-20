"""Prompt rendering.

Prompts live in files under ``templates/``, never in the database. Rendering
is deterministic: the same inputs always produce byte-identical text, which
is what makes the ledger prompt fingerprint meaningful.
"""

from __future__ import annotations

import hashlib
from functools import cached_property
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateNotFound

from mediaflow.core.errors import ConfigurationError

TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
TEMPLATE_SUFFIX = ".j2"


class PromptLibrary:
    """Loads and renders prompt templates.

    ``StrictUndefined`` makes a missing variable a loud failure at render
    time rather than a silently empty section of the prompt.
    """

    def __init__(self, template_dir: Path | None = None) -> None:
        self._dir = template_dir or TEMPLATE_DIR
        self._environment = Environment(
            loader=FileSystemLoader(self._dir),
            undefined=StrictUndefined,
            autoescape=False,  # plain text prompts, never HTML
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=False,
        )

    @cached_property
    def available(self) -> tuple[str, ...]:
        return tuple(sorted(p.stem for p in self._dir.glob(f"*{TEMPLATE_SUFFIX}")))

    def render(self, template_name: str, context: dict[str, Any]) -> str:
        try:
            template = self._environment.get_template(f"{template_name}{TEMPLATE_SUFFIX}")
        except TemplateNotFound as error:
            raise ConfigurationError(
                f"Prompt template {template_name!r} not found in {self._dir}."
            ) from error
        return template.render(**context).strip()

    def source_hash(self, template_name: str) -> str:
        """Fingerprint of the template source itself.

        Changing a prompt changes this, so a change in output quality can be
        traced back to the prompt edit that caused it.
        """
        path = self._dir / f"{template_name}{TEMPLATE_SUFFIX}"
        if not path.is_file():
            raise ConfigurationError(f"Prompt template {template_name!r} not found.")
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]

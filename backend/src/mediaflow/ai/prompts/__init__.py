"""Prompt templates and the loader that renders them.

Prompts are files, never database rows. The ledger stores only a fingerprint.
"""

from mediaflow.ai.prompts.loader import TEMPLATE_DIR, PromptLibrary

__all__ = ["TEMPLATE_DIR", "PromptLibrary"]

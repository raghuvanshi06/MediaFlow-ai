"""MediaFlow AI backend.

A modular monolith. Domain modules under ``modules/`` depend on the shared
kernel (``core/``, ``db/``, ``ai/``, ``jobs/``) but never on one another's
internals — module boundaries are the seams the system would be split along
if it ever needed to be.
"""

__version__ = "0.1.0"

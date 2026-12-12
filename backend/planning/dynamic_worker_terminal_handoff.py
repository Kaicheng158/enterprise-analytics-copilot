"""Compatibility name for verified terminal handoff; no independent run loop.

The rejected pre-read candidate is retained byte-for-byte in the v2 evidence
source-snapshots directory. Historical v2/v3 verdicts are not reinterpreted.
"""
from .dynamic_worker_verified_terminal import VerifiedTerminalDynamicWorker


class TerminalAwareDynamicWorker(VerifiedTerminalDynamicWorker):
    """Keep existing callers on the same verified implementation."""

# core/subagents/__init__.py
from core.subagents.subagent_configs import (
    SubagentConfig,
    SubagentManifest,
    load_subagent_manifest,
    is_write_allowed_for_subagent,
)

__all__ = [
    "SubagentConfig",
    "SubagentManifest",
    "load_subagent_manifest",
    "is_write_allowed_for_subagent",
]

"""
core/subagents/subagent_configs.py
=================================
Programmatic loader, schema validator, and write-boundary enforcement engine
for Antigravity 2.0 Subagents defined in `.agents/subagents.json`.
"""

from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union


WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SUBAGENTS_JSON_PATH = os.path.join(WORKSPACE_ROOT, ".agents", "subagents.json")

CANONICAL_SUBAGENT_NAMES = [
    "CaseResearchService",
    "AudioScriptService",
    "FootageMatchingService",
    "CapCutCompositionService",
    "AdversarialAuditService",
]


@dataclass
class WriteBoundary:
    allowed_path_patterns: List[str] = field(default_factory=list)
    forbidden_path_patterns: List[str] = field(default_factory=list)

    def is_path_allowed(
        self,
        target_path: Union[str, Path],
        workspace_root: Optional[Union[str, Path]] = None,
    ) -> bool:
        """
        Evaluates whether a target path is allowed for this subagent.
        Rules:
        1. Normalize path, collapse '..' segments, reject escapes outside workspace.
        2. Normalize Windows drive letter casing for case-insensitive workspace prefix matching.
        3. Check against forbidden_path_patterns (return False if matched).
        4. Check against allowed_path_patterns (return True if matched).
        5. Return False by default.
        """
        if workspace_root is None:
            workspace_root = WORKSPACE_ROOT

        target_str = str(target_path).strip()
        ws_str = str(workspace_root).strip()

        if not target_str:
            return False

        abs_ws = os.path.abspath(ws_str)

        if os.path.isabs(target_str):
            abs_target = os.path.abspath(target_str)
            try:
                rel_target = os.path.relpath(abs_target, abs_ws).replace("\\", "/")
            except (ValueError, OSError):
                return False
            if rel_target == ".." or rel_target.startswith("../"):
                return False
        else:
            rel_target = os.path.normpath(target_str).replace("\\", "/")
            if rel_target == ".." or rel_target.startswith("../"):
                return False
            try:
                combined_abs = os.path.abspath(os.path.join(abs_ws, target_str))
                check_rel = os.path.relpath(combined_abs, abs_ws).replace("\\", "/")
                if check_rel == ".." or check_rel.startswith("../"):
                    return False
            except (ValueError, OSError):
                return False

        if rel_target.startswith("./"):
            rel_target = rel_target[2:]

        for pattern in self.forbidden_path_patterns:
            norm_pattern = pattern.replace("\\", "/")
            if fnmatch.fnmatch(rel_target, norm_pattern):
                return False

        for pattern in self.allowed_path_patterns:
            norm_pattern = pattern.replace("\\", "/")
            if fnmatch.fnmatch(rel_target, norm_pattern):
                return True

        return False


@dataclass
class SubagentConfig:
    name: str
    display_name: str
    service_entrypoint: str
    description: str
    capabilities: Dict[str, Any]
    tool_whitelist: List[str]
    write_boundary: WriteBoundary
    skills: List[str]


@dataclass
class SubagentManifest:
    schema_url: str
    version: str
    workspace_default: Dict[str, Any]
    subagents: Dict[str, SubagentConfig]

    def get_subagent(self, name: str) -> Optional[SubagentConfig]:
        return self.subagents.get(name)

    def is_write_allowed(
        self,
        subagent_name: str,
        target_path: Union[str, Path],
        workspace_root: Optional[Union[str, Path]] = None,
    ) -> bool:
        subagent = self.get_subagent(subagent_name)
        if not subagent:
            return False
        return subagent.write_boundary.is_path_allowed(target_path, workspace_root=workspace_root)


def validate_subagent_manifest_dict(data: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Validates manifest structure against Antigravity 2.0 Subagent specifications.
    """
    errors: List[str] = []

    if "$schema" not in data:
        errors.append("Missing required field: '$schema'")
    if "version" not in data:
        errors.append("Missing required field: 'version'")
    
    ws_def = data.get("workspace_default", {})
    if not isinstance(ws_def, dict):
        errors.append("Field 'workspace_default' must be an object")
    else:
        if ws_def.get("mode") != "share":
            errors.append(f"Expected workspace_default.mode == 'share', got '{ws_def.get('mode')}'")

    subagents = data.get("subagents", [])
    if not isinstance(subagents, list):
        errors.append("Field 'subagents' must be a list")
    else:
        found_names = [sa.get("name") for sa in subagents if isinstance(sa, dict)]
        for canonical in CANONICAL_SUBAGENT_NAMES:
            if canonical not in found_names:
                errors.append(f"Missing canonical subagent: '{canonical}'")

        for idx, sa in enumerate(subagents):
            if not isinstance(sa, dict):
                errors.append(f"Subagent entry at index {idx} must be a dict")
                continue
            name = sa.get("name", f"index_{idx}")
            for req in ["name", "display_name", "service_entrypoint", "description", "capabilities", "tool_whitelist", "write_boundary", "skills"]:
                if req not in sa:
                    errors.append(f"Subagent '{name}' missing required field: '{req}'")

            wb = sa.get("write_boundary", {})
            if not isinstance(wb, dict):
                errors.append(f"Subagent '{name}' write_boundary must be a dict")
            else:
                if not wb.get("allowed_path_patterns"):
                    errors.append(f"Subagent '{name}' allowed_path_patterns cannot be empty")
                if not wb.get("forbidden_path_patterns"):
                    errors.append(f"Subagent '{name}' forbidden_path_patterns cannot be empty")

    return (len(errors) == 0, errors)


def load_subagent_manifest(manifest_path: Optional[str] = None) -> SubagentManifest:
    """
    Loads and parses `.agents/subagents.json`.
    """
    path = manifest_path or SUBAGENTS_JSON_PATH
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Subagents manifest not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    is_valid, errors = validate_subagent_manifest_dict(data)
    if not is_valid:
        raise ValueError(f"Invalid subagent manifest schema: {'; '.join(errors)}")

    subagents_dict: Dict[str, SubagentConfig] = {}
    for sa in data.get("subagents", []):
        wb_data = sa.get("write_boundary", {})
        wb = WriteBoundary(
            allowed_path_patterns=wb_data.get("allowed_path_patterns", []),
            forbidden_path_patterns=wb_data.get("forbidden_path_patterns", []),
        )
        subagent = SubagentConfig(
            name=sa["name"],
            display_name=sa["display_name"],
            service_entrypoint=sa["service_entrypoint"],
            description=sa["description"],
            capabilities=sa["capabilities"],
            tool_whitelist=sa["tool_whitelist"],
            write_boundary=wb,
            skills=sa["skills"],
        )
        subagents_dict[subagent.name] = subagent

    return SubagentManifest(
        schema_url=data["$schema"],
        version=data["version"],
        workspace_default=data["workspace_default"],
        subagents=subagents_dict,
    )


def is_write_allowed_for_subagent(
    subagent_name: str,
    target_path: Union[str, Path],
    manifest_path: Optional[str] = None,
    workspace_root: Optional[Union[str, Path]] = None,
) -> bool:
    """
    Convenience function to check whether a given subagent is permitted to write to a path.
    """
    manifest = load_subagent_manifest(manifest_path)
    return manifest.is_write_allowed(subagent_name, target_path, workspace_root=workspace_root)

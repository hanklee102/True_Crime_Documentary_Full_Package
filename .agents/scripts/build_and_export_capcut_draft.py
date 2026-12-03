import importlib.util
import os
import sys

TARGET = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    ".agents",
    "skills",
    "forensic-capcut-draft-builder",
    "scripts",
    "build_and_export_capcut_draft.py",
)

spec = importlib.util.spec_from_file_location("real_builder", TARGET)
mod = importlib.util.module_from_spec(spec)
sys.modules["scripts.build_and_export_capcut_draft"] = mod
spec.loader.exec_module(mod)

for attr in dir(mod):
    if not attr.startswith("__"):
        globals()[attr] = getattr(mod, attr)

if __name__ == "__main__":
    if hasattr(mod, "main"):
        sys.exit(mod.main())

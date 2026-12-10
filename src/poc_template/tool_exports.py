"""Read only fixed, hash-bound public tool files; never execute their code."""
import hashlib
from pathlib import Path
import re

from .stage_guidance import strict_json

RUNTIME_FILES = frozenset("tools/poc-runtime/" + name for name in
                          ("adapters.py", "credentials.py", "launch.py", "processes.py"))
MANIFEST = "tools/poc-runtime/export-manifest.json"


def _read(root: Path, relative: str, maximum: int) -> bytes:
    path = root / relative
    if any(part.is_symlink() for part in (path, *path.parents) if part != root.parent):
        raise ValueError("Public tool export contains a symlink")
    try:
        if not path.is_file() or path.stat().st_size > maximum:
            raise ValueError("Public tool export is missing or oversized")
        with path.open("rb") as stream:
            data = stream.read(maximum + 1)
        if len(data) > maximum:
            raise ValueError("Public tool export is oversized")
        return data
    except OSError:
        raise ValueError("Public tool export cannot be read") from None


def application_runtime_files(root: Path) -> dict[str, bytes]:
    # Canonicalize the declared root once (macOS /var is an OS alias), then
    # reject any symlink introduced inside the source bundle.
    root = root.resolve()
    if not (root / "tools/poc-runtime").exists() and not (root / "tools/poc-runtime").is_symlink():
        return {}  # Older/minimal seed fixtures have no application runtime.
    raw = _read(root, MANIFEST, 16384)
    try:
        manifest = strict_json(raw.decode("utf-8"))
    except (UnicodeError, ValueError, TypeError, RecursionError):
        raise ValueError("Invalid public application runtime manifest") from None
    if (not isinstance(manifest, dict) or set(manifest) != {"schema_version", "bundle", "version", "source_revision", "source_worktree_state", "files"}
        or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
        or manifest["bundle"] != "poc-runtime" or manifest["version"] != "1.0.0"
        or not isinstance(manifest["source_revision"], str) or not re.fullmatch(r"[0-9a-f]{40}", manifest["source_revision"])
        or manifest["source_worktree_state"] not in ("clean", "dirty")
        or not isinstance(manifest["files"], dict) or set(manifest["files"]) != RUNTIME_FILES):
        raise ValueError("Unsupported public application runtime manifest")
    exported = {MANIFEST: raw}
    for relative in sorted(RUNTIME_FILES):
        expected = manifest["files"][relative]
        data = _read(root, relative, 131072)
        if (not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected)
            or hashlib.sha256(data).hexdigest() != expected):
            raise ValueError("Public application runtime digest mismatch")
        exported[relative] = data
    return exported

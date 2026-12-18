"""
Bootstrap module for FreeCAD automation scripts.
Handles stdin→JSON input and stdout→JSON output protocol.
All debug output goes to stderr to keep stdout clean for JSON.
"""

import sys
import json
from _config_utils import normalize_config

MAX_STDIN_BYTES = 10 * 1024 * 1024


def log(msg):
    """Print debug message to stderr (captured by Node.js for logging)."""
    print(f"[freecad] {msg}", file=sys.stderr, flush=True)


def safe_filename_component(value, default="unnamed"):
    """Return a single safe filename component (strip path traversal segments)."""
    text = str(value or "").strip().replace("\\", "/").replace("\x00", "")
    text = text.split("/")[-1]
    if text in {"", ".", ".."}:
        return default
    return text


def read_input():
    """Read JSON config from stdin."""
    raw_bytes = sys.stdin.buffer.read(MAX_STDIN_BYTES + 1)
    if len(raw_bytes) > MAX_STDIN_BYTES:
        respond_error("Input too large", details=f"stdin exceeds {MAX_STDIN_BYTES} bytes")
    if not raw_bytes.strip():
        raise ValueError("No input received on stdin")
    # Always decode stdin as UTF-8 to avoid locale-dependent surrogate escapes.
    raw = raw_bytes.decode("utf-8")
    return normalize_config(json.loads(raw))


def respond(data):
    """Write JSON response to stdout and exit."""
    # FreeCADCmd may expose ASCII stdout even when the caller requests UTF-8.
    print(json.dumps(data, ensure_ascii=True), flush=True)
    sys.exit(0)


def respond_error(msg, details=None, code=None):
    """Write error JSON to stdout and exit non-zero while keeping stdout parseable."""
    result = {"success": False, "error": str(msg)}
    if code:
        result["code"] = str(code)
    if details:
        result["details"] = details
    print(json.dumps(result, ensure_ascii=True), flush=True)
    sys.exit(1)


def init_freecad():
    """Initialize FreeCAD environment. Must be called before any FreeCAD imports."""
    import FreeCAD
    version = ".".join(str(part) for part in FreeCAD.Version()[:3])
    log(f"FreeCAD {version} initialized via {sys.executable} on {sys.platform}")
    return FreeCAD

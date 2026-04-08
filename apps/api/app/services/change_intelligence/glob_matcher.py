"""Shared recursive glob matcher for change intelligence.

Both the diff classifier and agent mapper need to match file paths
against glob patterns with ** support. Python 3.12's fnmatch and
PurePosixPath.match don't support ** — this module provides a
correct implementation.
"""

from __future__ import annotations

import fnmatch
import re


def path_matches(file_path: str, pattern: str) -> bool:
    """Match a file path against a glob pattern, supporting ** for recursive.

    Converts glob to regex with proper ** handling using placeholder tokens
    to avoid double-substitution of * inside already-replaced patterns.

    Examples:
        path_matches("prompts/system.txt", "**/prompts/**") → True
        path_matches("src/agent/handler.py", "src/**/*.py") → True
        path_matches("agent.yaml", "*.yaml") → True
    """
    fp = file_path.lower()
    pat = pattern.lower()

    # If pattern has no **, use simple fnmatch
    if "**" not in pat:
        return fnmatch.fnmatch(fp, pat)

    # Step 1: Replace ** patterns with placeholders
    pat = pat.replace("**/", "\x00STARSTAR_SLASH\x00")
    pat = pat.replace("/**", "\x00SLASH_STARSTAR\x00")
    pat = pat.replace("**", "\x00STARSTAR\x00")

    # Step 2: Escape regex special chars
    pat = re.escape(pat)

    # Step 3: Replace single-glob patterns
    pat = pat.replace(r"\*", "[^/]*")
    pat = pat.replace(r"\?", "[^/]")

    # Step 4: Replace placeholders with regex equivalents
    pat = pat.replace("\x00STARSTAR_SLASH\x00", "(.*/)?")
    pat = pat.replace("\x00SLASH_STARSTAR\x00", "(/.*)?")
    pat = pat.replace("\x00STARSTAR\x00", ".*")

    return bool(re.match(f"^{pat}$", fp))

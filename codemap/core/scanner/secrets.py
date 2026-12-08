"""Line-based secret detection. Findings carry only (rel_path, line, kind), never the value."""

from __future__ import annotations

import re
from bisect import bisect_right

from codemap.core.models.scan import SecretFinding

# (kind, pattern, group holding the candidate value for placeholder checks or 0 for the whole match)
_PATTERNS: list[tuple[str, re.Pattern[str], int]] = [
    ("aws_access_key", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])"), 0),
    ("private_key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"), -1),
    ("github_token", re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{36,}"), 0),
    ("github_token", re.compile(r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{40,}"), 0),
    ("slack_token", re.compile(r"(?<![A-Za-z0-9])xox[baprs]-[A-Za-z0-9-]{10,}"), 0),
    ("google_api_key", re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_\-]{35}"), 0),
    ("stripe_key", re.compile(r"(?<![A-Za-z0-9])[sr]k_live_[0-9A-Za-z]{16,}"), 0),
    ("jwt", re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), 0),
    (
        "generic_api_key",
        re.compile(
            r"""(?i)(?:secret|token|api[_\-]?key|apikey|password|passwd)[A-Za-z0-9_.\-]{0,40}["']?"""
            r"""[ \t]{0,8}(?::=|=>|=|:)[ \t]{0,8}[rbuf]?(["'`])([^"'`\s]{8,512})\1"""
        ),
        2,
    ),
]

_PLACEHOLDER_WORDS = (
    "xxx",
    "changeme",
    "change_me",
    "change-me",
    "your_",
    "your-",
    "yourapikey",
    "placeholder",
    "example",
    "redacted",
    "dummy",
    "replace_me",
    "replaceme",
    "<",
    "${",
    "{{",
    "%(",
    "***",
    "...",
)


def _is_placeholder(value: str) -> bool:
    v = value.strip().lower()
    if not v:
        return True
    if any(w in v for w in _PLACEHOLDER_WORDS):
        return True
    if len(set(v)) <= 2:  # "aaaaaaaa", "00000000"
        return True
    if "://" in v:  # URLs, connection strings without credentials are not secrets by themselves
        return "@" not in v
    if v.startswith("$") or v.startswith("process.env") or v.startswith("os.environ"):
        return True
    return False


def detect_secrets(text: str, rel_path: str) -> list[SecretFinding]:
    """Return likely secrets in ``text`` as (rel_path, line, kind). Never returns the value."""
    if not text:
        return []
    starts = [0]
    find = text.find
    pos = find("\n")
    while pos != -1:
        starts.append(pos + 1)
        pos = find("\n", pos + 1)
    found: set[tuple[int, str]] = set()
    for kind, pattern, group in _PATTERNS:
        for m in pattern.finditer(text):
            if group >= 0:
                value = m.group(group)
                if _is_placeholder(value):
                    continue
            line = bisect_right(starts, m.start())
            found.add((line, kind))
    return [SecretFinding(rel_path=rel_path, line=line, kind=kind) for line, kind in sorted(found)]

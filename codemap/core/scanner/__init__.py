"""Safe file discovery, ignore rules, language detection, secret detection.

Owner: scanner-agent. Public API is defined in docs/parser-interface.md (section "Scanner API").
"""

from codemap.core.scanner.analyze import analyze_file, count_lines, scan
from codemap.core.scanner.discovery import IGNORE_DIRS, discover, is_sensitive_name
from codemap.core.scanner.paths import safe_join
from codemap.core.scanner.secrets import detect_secrets

__all__ = [
    "IGNORE_DIRS",
    "analyze_file",
    "count_lines",
    "detect_secrets",
    "discover",
    "is_sensitive_name",
    "safe_join",
    "scan",
]

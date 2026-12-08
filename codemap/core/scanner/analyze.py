"""Per-file analysis: read bytes, count lines, detect secrets, run the language adapter."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from codemap.core.models.scan import DiscoveredFile, FileScan, FileStatus, ScanConfig, SecretFinding
from codemap.core.parsers.registry import get_adapter
from codemap.core.scanner.discovery import discover
from codemap.core.scanner.paths import safe_join
from codemap.core.scanner.secrets import detect_secrets


def count_lines(text: str) -> int:
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def _sensitive_finding(discovered: DiscoveredFile) -> list[SecretFinding]:
    if discovered.is_sensitive:
        return [SecretFinding(rel_path=discovered.rel_path, line=1, kind="sensitive_file")]
    return []


def analyze_file(root: Path, discovered: DiscoveredFile) -> FileScan:
    """Analyze one discovered file. Never raises; failures become status ``error``."""
    if discovered.skip_reason:
        return FileScan(file=discovered, status=FileStatus.SKIPPED, secrets=_sensitive_finding(discovered))
    try:
        path = safe_join(root, discovered.rel_path)
        with open(path, "rb") as fh:
            data = fh.read()
    except ValueError:
        return FileScan(file=discovered, status=FileStatus.ERROR, error="unsafe path rejected")
    except OSError as exc:
        return FileScan(file=discovered, status=FileStatus.ERROR, error=f"read failed: {type(exc).__name__}")
    try:
        text = data.decode("utf-8", errors="replace")
        line_count = count_lines(text)
        secrets = _sensitive_finding(discovered) + detect_secrets(text, discovered.rel_path)
        adapter = get_adapter(discovered.language) if discovered.language else None
        if adapter is None:
            return FileScan(file=discovered, status=FileStatus.UNSUPPORTED, line_count=line_count, secrets=secrets)
        parse = adapter.parse(data, discovered.rel_path)
        return FileScan(file=discovered, status=FileStatus.PARSED, line_count=line_count, parse=parse, secrets=secrets)
    except Exception as exc:  # noqa: BLE001 - never let one file stop the scan
        return FileScan(file=discovered, status=FileStatus.ERROR, error=f"analysis failed: {type(exc).__name__}")


def scan(root: Path, config: ScanConfig | None = None) -> Iterator[FileScan]:
    """Discover and analyze every file under ``root`` in sorted (deterministic) order."""
    result = discover(root, config)
    for discovered in result.files:
        yield analyze_file(result.root, discovered)

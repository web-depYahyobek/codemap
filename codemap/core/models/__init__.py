"""Shared contracts: enums, ids, scanner/parser data, SQLite schema, store protocol.

CONTRACT FOLDER: only the lead edits files here. See docs/graph-schema.md.
"""

from .ids import ROOT_DIR_ID, dir_id, file_id, kind_of, module_id, normalize_rel_path, parent_dir_id, path_of, symbol_id
from .scan import (
    CallInfo,
    DiscoveredFile,
    DiscoveryResult,
    FileScan,
    FileStatus,
    ImportInfo,
    ParseResult,
    ScanConfig,
    SecretFinding,
    SymbolInfo,
)
from .types import (
    SCANNER_VERSION,
    SCHEMA_VERSION,
    Confidence,
    EdgeKind,
    Evidence,
    GraphEdge,
    GraphNode,
    Language,
    NodeKind,
    SymbolKind,
)

__all__ = [
    "ROOT_DIR_ID", "dir_id", "file_id", "kind_of", "module_id", "normalize_rel_path",
    "parent_dir_id", "path_of", "symbol_id",
    "CallInfo", "DiscoveredFile", "DiscoveryResult", "FileScan", "FileStatus", "ImportInfo",
    "ParseResult", "ScanConfig", "SecretFinding", "SymbolInfo",
    "SCANNER_VERSION", "SCHEMA_VERSION", "Confidence", "EdgeKind", "Evidence", "GraphEdge",
    "GraphNode", "Language", "NodeKind", "SymbolKind",
]

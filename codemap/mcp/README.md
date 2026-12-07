# codemap.mcp (extension point, not implemented)

Reserved for a **read-only** MCP server in a later phase. Planned tools:
`get_project_overview`, `search_symbols`, `get_file_summary`, `trace_dependencies`,
`get_change_impact`, `export_context`.

It must reuse `codemap.core.models.store.GraphStore` and `codemap.export`, and must never
execute repository commands.

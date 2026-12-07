# codemap.ai (extension point, not implemented)

Phase 1 ships with **no AI**. This folder is reserved for later phases:

- provider-neutral model adapters (Claude and others, user-supplied credentials only),
- evidence retrieval from the local index,
- prompt templates that answer only from cited evidence.

Rules for whoever implements it: AI is optional, off by default, never required for
scanning, and must cite file paths and line ranges that are validated against the index.

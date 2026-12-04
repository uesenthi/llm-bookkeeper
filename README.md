# LLM Bookkeeper

File Index & LLM Lookup Service: staging-to-target file ingestion with text indexing,
an active glossary, image quality/face processing, duplicate (burst) detection, and an
MCP server for LLM lookup, tagging, and reorganization.

See [ticket-plan.json](ticket-plan.json) for the full ticket plan and this project's
conventions.

## Development

Python 3.11+ with [uv](https://docs.astral.sh/uv/).

```bash
uv sync               # create .venv and install dependencies (incl. dev/test)
uv run pytest         # run the test suite
uv run app --check    # validate the configuration; exits 0 on success
```

## Configuration

The service reads a TOML config file. The default location is `config/default.toml`,
which can be overridden with `--config <path>` or the `LLMBK_CONFIG` environment
variable. Every individual value can also be overridden via an `LLMBK_*` environment
variable.

| Key | Env var | Default | Description |
| --- | --- | --- | --- |
| `[app] staging_dir` | `LLMBK_STAGING_DIR` | `./staging` | Directory where new files are dropped for ingestion. |
| `[app] target_dir` | `LLMBK_TARGET_DIR` | `./target` | Directory where ingested files are moved to. |
| `[app] db_path` | `LLMBK_DB_PATH` | `./llm_bookkeeper.db` | SQLite database file (WAL mode). |
| `[thresholds] poll_interval_seconds` | `LLMBK_POLL_INTERVAL_SECONDS` | `5` | Seconds between staging-dir poll cycles. |
| `[thresholds] size_stability_polls` | `LLMBK_SIZE_STABILITY_POLLS` | `2` | Consecutive polls with unchanged file size before a file is considered stable. |
| `[thresholds] burst_window_seconds` | `LLMBK_BURST_WINDOW_SECONDS` | `3` | Window (seconds) for matching burst/duplicate images. |
| `[thresholds] max_read_chars` | `LLMBK_MAX_READ_CHARS` | `8192` | Maximum characters returned by a file read (e.g. via MCP `read_file`). |
| `[endpoints] embedding` | `LLMBK_EMBEDDING_ENDPOINT` | `https://api.openai.com/v1/embeddings` | Endpoint used for text/image embeddings. |
| `[endpoints] vision` | `LLMBK_VISION_ENDPOINT` | `https://api.openai.com/v1/chat/completions` | Endpoint used for server-side vision analysis. |

`app --check` validates that the config file exists, parses, contains all required
values with valid types, and that the staging and target directories exist. It exits
`0` on success and `1` on failure.

# jormal-tools

A monorepo of independently versioned Python tools and shared libraries, invoked through a single root dispatcher.

## Layout

```text
.
|-- tools.py     # Root dispatcher
|-- tools/       # One subdirectory per tool, each with its own pyproject.toml
|-- libs/        # One subdirectory per shared library, each with its own pyproject.toml
`-- docs/        # Documentation (Korean): wiki/ and tickets/
```

Each tool and library owns its version, dependencies, and virtual environment. There is no shared lockfile.

## Requirements

- Python 3.13 (pinned via `.python-version`; uv reads this file automatically)
- [`uv`](https://docs.astral.sh/uv/) — the dispatcher uses `uv run` to invoke each tool in its own environment.

To bootstrap a local development environment at the repo root:

```bash
uv venv            # Creates .venv/ using the pinned Python version
source .venv/bin/activate
```

Per-tool environments are created on demand by `uv run` and are independent from this root venv.

## Usage

```bash
./tools.py               # List registered tools
./tools.py --help        # Show dispatcher options
./tools.py <tool> [args] # Run a tool; everything after <tool> is forwarded verbatim
```

A tool is registered automatically once its directory exists under `tools/` and contains a `pyproject.toml`.

## Adding a tool

1. Create `tools/<tool-name>/` with a `pyproject.toml`.
2. Expose a console script named exactly `<tool-name>` (the dispatcher invokes it by that name).
3. Place package code under `tools/<tool-name>/src/<tool_name>/`.
4. Declare any `libs/` dependency as a local path dependency in the tool's `pyproject.toml`.

## Adding a shared library

1. Create `libs/<lib-name>/` with a `pyproject.toml`.
2. Place package code under `libs/<lib-name>/src/<lib_name>/`.
3. Consumers (tools or other libs) reference it via a local path dependency. Do not import library source directly across project boundaries.

## Linting & Formatting

[Ruff](https://docs.astral.sh/ruff/) is the single source of truth for style. Shared rules live in `ruff.toml` at the repo root; tools or libraries may extend it with their own `ruff.toml`.

```bash
.venv/bin/ruff check .         # Lint
.venv/bin/ruff check --fix .   # Lint + auto-fix
.venv/bin/ruff format .        # Format
```

Or without activating the venv: `uvx ruff check .` / `uvx ruff format .`.

## Documentation

- `docs/wiki/` — LLM-maintained knowledge base. See `docs/wiki/about.md` for the conceptual pattern.
- `docs/tickets/` — frozen, per-issue plans. Created only on explicit request.

## Agent instructions

`CLAUDE.md` and `AGENTS.md` (kept in sync) hold the working rules for LLM agents operating in this repository.

# Installation

## Requirements

- Python 3.11 or newer
- `uv`
- A Git repository when running repository-aware commands

## Install Globally

From this checkout:

```bash
uv tool install .
```

Refresh an existing global install after local changes:

```bash
uv tool install . --reinstall
```

Check the installed command:

```bash
gitai --help
```

If the command is not found, update your shell integration:

```bash
uv tool update-shell
```

Restart the terminal after updating the shell.

## Development Install

For local development:

```bash
uv sync
uv run gitai --help
```

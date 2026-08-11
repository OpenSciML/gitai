# Contributing

Thanks for improving `gitai`.

## Development

Use `uv` for local development:

```bash
uv sync
uv run gitai --help
```

Run the repository checks before opening a pull request:

```bash
make check
```

Build package artifacts when changing packaging metadata:

```bash
make build
```

## Secrets

Do not commit provider API keys, `.env` files, or generated local config. Use
`.env.example` for placeholder documentation and `gitai setup` for local
provider configuration.

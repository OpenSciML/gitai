.PHONY: check build docs help

help:
	@echo "Targets:"
	@echo "  check  - run syntax and CLI smoke checks"
	@echo "  build  - build source and wheel distributions"
	@echo "  docs   - build MkDocs site"

check:
	uv run python -m compileall src aicommit.py
	uv run gitai --help
	uv run gitai setup --help
	uv run gitai commit --help

build:
	uv build

docs:
	uv run --group docs mkdocs build --strict

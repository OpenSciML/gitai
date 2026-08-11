"""Command line entry point for gitai."""

from __future__ import annotations

from enum import Enum
from typing import Annotated, cast

import click
import typer
from InquirerPy import inquirer

from gitai.config import CONFIG_PATH, save_provider_config
from gitai.commit import (
    CommitMessageLength,
    Provider,
    apply_git_commit,
    generate_commit_message,
    has_staged_changes,
    render_commit_message,
)
from gitai.providers import default_model, list_chat_models, validate_provider_key


class ProviderOption(str, Enum):
    """Supported LiteLLM providers."""

    gemini = "gemini"
    openai = "openai"
    anthropic = "anthropic"


class CommitLengthOption(str, Enum):
    """Supported commit message lengths."""

    short = "short"
    long = "long"


PROVIDER_CHOICES = [item.value for item in ProviderOption]

app = typer.Typer(
    help="Tiny AI-powered command line utilities for working with Git repositories.",
    no_args_is_help=True,
)


@app.callback()
def root() -> None:
    """Tiny AI-powered command line utilities for working with Git repositories."""


def _select_provider(provider: ProviderOption | None) -> Provider:
    """Return a provider from an option or an interactive prompt."""

    if provider is not None:
        return cast(Provider, provider.value)

    selected = inquirer.select(
        message="Select provider:",
        choices=PROVIDER_CHOICES,
        default=ProviderOption.gemini.value,
    ).execute()
    return cast(Provider, selected)


def _prompt_api_key(provider: Provider) -> str:
    """Prompt for a provider API key without echoing input."""

    return str(
        inquirer.secret(
            message=f"{provider.upper()} API key:",
            transformer=lambda _: "[hidden]",
            validate=lambda value: bool(str(value).strip()),
            invalid_message="API key cannot be empty.",
        ).execute()
    )


def _select_model(provider: Provider) -> str:
    """Prompt the user to select a known model for a provider."""

    models = list_chat_models(provider)
    default = default_model(provider)
    if default not in models:
        models.insert(0, default)

    selected = inquirer.select(
        message="Select default model:",
        choices=models,
        default=default,
        instruction="Use arrow keys; type to filter.",
        max_height="70%",
    ).execute()
    return str(selected)


def _format_validation_error(provider: Provider, model: str, exc: Exception) -> str:
    """Return a concise setup validation error for users."""

    error_text = str(exc)
    if "API key not valid" in error_text or "API_KEY_INVALID" in error_text:
        return f"The {provider} API key is invalid. Please check the key and try again."
    if "AuthenticationError" in error_text or "authentication" in error_text.lower():
        return f"The {provider} API key could not be authenticated for {model}."
    return f"Could not validate {provider} API key for {model}: {error_text}"


@app.command()
def setup(
    provider: Annotated[
        ProviderOption | None,
        typer.Option(help="Provider to configure."),
    ] = None,
    api_key: Annotated[
        str | None,
        typer.Option(
            "--api-key",
            help="API key to save. If omitted, gitai prompts securely.",
        ),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option(help="Default LiteLLM model for this provider."),
    ] = None,
    validate: Annotated[
        bool,
        typer.Option(
            "--validate/--skip-validation",
            help="Validate the API key and selected model before saving.",
        ),
    ] = True,
) -> None:
    """Save provider credentials in the user gitai config file."""

    selected_provider = _select_provider(provider)
    if api_key is None:
        api_key = _prompt_api_key(selected_provider)

    if not api_key.strip():
        raise typer.BadParameter("API key cannot be empty.")

    selected_model = model.strip() if model else _select_model(selected_provider)

    if validate:
        with typer.progressbar(length=1, label="Validating API key") as progress:
            try:
                validate_provider_key(
                    provider=selected_provider,
                    api_key=api_key.strip(),
                    model=selected_model,
                )
            except Exception as exc:
                raise click.ClickException(
                    _format_validation_error(selected_provider, selected_model, exc)
                ) from None
            progress.update(1)

    saved_path = save_provider_config(
        provider=selected_provider,
        api_key=api_key.strip(),
        model=selected_model,
    )
    typer.echo(f"Saved {selected_provider} configuration to {saved_path}")


@app.command()
def commit(
    staged: Annotated[
        bool,
        typer.Option(
            "--staged",
            help="Require staged changes instead of falling back to unstaged changes.",
        ),
    ] = False,
    provider: Annotated[
        ProviderOption,
        typer.Option(help="LLM provider used through LiteLLM."),
    ] = ProviderOption.gemini,
    model: Annotated[
        str | None,
        typer.Option(help=f"LiteLLM model name. Defaults to {CONFIG_PATH} or provider default."),
    ] = None,
    max_chars: Annotated[
        int,
        typer.Option(
            "--max-chars",
            min=1,
            help="Maximum diff characters sent to the model.",
        ),
    ] = 50000,
    length: Annotated[
        CommitLengthOption,
        typer.Option(
            "--length",
            help="Commit message length.",
        ),
    ] = CommitLengthOption.long,
    apply: Annotated[
        bool,
        typer.Option(
            "--apply",
            help="Create the git commit after generating the message.",
        ),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            "-y",
            help="Skip confirmation when used with --apply.",
        ),
    ] = False,
    cwd: Annotated[
        str | None,
        typer.Option(help="Repository path. Defaults to the current working directory."),
    ] = None,
) -> None:
    """Generate a Conventional Commit message from the current diff."""

    if apply and not has_staged_changes(cwd):
        raise click.ClickException(
            "No staged changes found. Stage files before using --apply."
        )

    message = generate_commit_message(
        provider=cast(Provider, provider.value),
        model=model,
        staged=staged or apply,
        max_chars=max_chars,
        message_length=cast(CommitMessageLength, length.value),
        cwd=cwd,
    )
    output = render_commit_message(
        message,
        message_length=cast(CommitMessageLength, length.value),
    )
    typer.echo(output, nl=False)

    if not apply:
        return

    typer.echo("\nProposed commit message:\n", err=True)
    typer.echo(output, nl=False, err=True)

    if not yes and not typer.confirm("Proceed with this commit?", default=False):
        typer.echo("Commit aborted.", err=True)
        raise typer.Exit(1)

    apply_git_commit(output, cwd=cwd)
    typer.echo("Committed successfully.", err=True)


def main() -> None:
    """Run the gitai command line application."""

    app()


if __name__ == "__main__":
    main()

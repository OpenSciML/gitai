"""Generate Conventional Commit messages from Git diffs."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv

from gitai.config import get_configured_api_key, get_configured_model
from gitai.providers import default_model

load_dotenv()

Provider = Literal["gemini", "openai", "anthropic"]
CommitMessageLength = Literal["short", "long"]

CONVENTIONAL_TYPES = {
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
}

TITLE_RE = re.compile(
    r"^(?P<type>build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)"
    r"(?P<scope>\([a-z0-9._/-]+\))?(?P<breaking>!)?: (?P<subject>.+)$"
)

SYSTEM_PROMPT = """You are a senior software engineer generating high-quality Git commit messages.

Follow these rules carefully:
- Be precise and grounded only in the provided diff.
- Do not invent changes not present in the diff.
- Use the Conventional Commits standard for the title.
- Choose exactly one type: build, chore, ci, docs, feat, fix, perf, refactor, revert, style, test.
- Add a short lowercase scope only when it is obvious from the diff.
- Use imperative mood for the subject.
- Keep the full title under 72 characters when possible.
- Do not end the title with a period.
- Return valid JSON only.
- Use this JSON schema exactly:
{
  "title": "type(optional-scope): imperative subject",
  "body": "short paragraph explaining the change",
  "bullets": ["specific change", "specific change"],
  "breaking_change": "optional breaking-change note or empty string"
}
"""

COMMIT_USER_PROMPT = """Analyze the following git diff and generate a Conventional Commit message.

Message length: {message_length}

Length rules:
- short: return only a precise Conventional Commit title; set body, bullets, and breaking_change to empty values unless a breaking-change note is required.
- long: return a Conventional Commit title plus a concise body, specific bullet list, and breaking-change note when relevant.

Return JSON only.

DIFF:
{diff}
"""


@dataclass(frozen=True)
class CommitMessage:
    """Structured commit message returned by the model."""

    title: str
    body: str
    bullets: list[str]
    breaking_change: str
    raw_text: str


def run_git(args: list[str], cwd: str | None = None, check: bool = True) -> str:
    """Run a Git command and return stripped stdout."""

    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip()


def ensure_git_repo(cwd: str | None = None) -> None:
    """Exit when cwd is not inside a Git work tree."""

    try:
        run_git(["rev-parse", "--is-inside-work-tree"], cwd=cwd)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            "Not inside a git repository. Run gitai from a repo root or subdirectory."
        ) from exc


def has_staged_changes(cwd: str | None = None) -> bool:
    """Return whether the repo has staged changes."""

    result = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 1


def has_unstaged_changes(cwd: str | None = None) -> bool:
    """Return whether the repo has unstaged tracked-file changes."""

    result = subprocess.run(
        ["git", "diff", "--quiet"],
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 1


def get_commit_diff(*, staged: bool, cwd: str | None = None) -> str:
    """Get the diff used to generate a commit message."""

    if staged:
        diff = run_git(["diff", "--cached"], cwd=cwd)
        if not diff:
            raise SystemExit("No staged changes found to summarize.")
        return diff

    if has_staged_changes(cwd):
        diff = run_git(["diff", "--cached"], cwd=cwd)
        if diff:
            return diff

    if has_unstaged_changes(cwd):
        diff = run_git(["diff"], cwd=cwd)
        if diff:
            return diff

    raise SystemExit("No staged or unstaged tracked changes found to summarize.")


def trim_diff(diff: str, max_chars: int) -> str:
    """Trim large diffs to keep model requests bounded."""

    if max_chars <= 0:
        raise SystemExit("--max-chars must be greater than zero.")
    if len(diff) <= max_chars:
        return diff
    return diff[:max_chars] + "\n\n[...diff truncated for model input size...]"


def get_api_key(provider: Provider) -> str:
    """Read the API key expected by the selected provider."""

    env_map = {
        "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "openai": ("OPENAI_API_KEY",),
        "anthropic": ("ANTHROPIC_API_KEY",),
    }

    for env_var in env_map[provider]:
        api_key = os.getenv(env_var)
        if api_key:
            return api_key

    api_key = get_configured_api_key(provider)
    if api_key:
        return api_key

    expected = " or ".join(env_map[provider])
    raise SystemExit(
        f"{expected} is not set and no saved key exists. "
        f"Run: gitai setup --provider {provider}"
    )


def call_litellm(
    *,
    model: str,
    api_key: str,
    provider: Provider,
    system_prompt: str,
    user_prompt: str,
) -> str:
    """Call LiteLLM and return the model text content."""

    try:
        from litellm import completion
    except Exception as exc:
        raise SystemExit(
            "LiteLLM is not installed. Install this package with its dependencies first."
        ) from exc

    env_var_map = {
        "gemini": "GEMINI_API_KEY",
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }
    os.environ[env_var_map[provider]] = api_key

    response = completion(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        response_format={"type": "json_object"},
    )

    try:
        text = response.choices[0].message.content
    except Exception as exc:
        raise SystemExit("LiteLLM returned an unexpected response shape.") from exc

    if not text:
        raise SystemExit("LiteLLM returned an empty response.")

    return text


def parse_commit_message(raw_text: str) -> CommitMessage:
    """Parse and validate the model's JSON commit message."""

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            "Model response was not valid JSON. Try again with a smaller diff or different model.\n"
            f"Raw response:\n{raw_text}"
        ) from exc

    title = str(data.get("title", "")).strip()
    body = str(data.get("body", data.get("description", ""))).strip()
    bullets_data = data.get("bullets", [])
    breaking_change = str(data.get("breaking_change", "")).strip()

    if not isinstance(bullets_data, list):
        bullets_data = []
    bullets = [str(item).strip() for item in bullets_data if str(item).strip()]

    validate_title(title)

    return CommitMessage(
        title=title,
        body=body,
        bullets=bullets,
        breaking_change=breaking_change,
        raw_text=raw_text,
    )


def validate_title(title: str) -> None:
    """Validate a Conventional Commit title."""

    if not title:
        raise SystemExit("Model output did not include a commit title.")

    match = TITLE_RE.match(title)
    if not match:
        allowed = ", ".join(sorted(CONVENTIONAL_TYPES))
        raise SystemExit(
            "Model output did not follow Conventional Commits.\n"
            f"Expected '<type>(optional-scope): <subject>' using one of: {allowed}.\n"
            f"Raw title: {title}"
        )

    subject = match.group("subject").strip()
    if not subject:
        raise SystemExit("Model output included an empty commit subject.")
    if subject.endswith("."):
        raise SystemExit("Model output ended the commit title with a period.")


def render_commit_message(
    message: CommitMessage,
    *,
    message_length: CommitMessageLength = "long",
) -> str:
    """Render a structured commit message into Git's commit-message format."""

    lines = [message.title]
    if message_length == "short":
        return message.title.strip() + "\n"

    body_parts: list[str] = []

    if message.body:
        body_parts.append(message.body)
    if message.bullets:
        body_parts.extend(f"- {item}" for item in message.bullets)
    if message.breaking_change:
        body_parts.append(f"BREAKING CHANGE: {message.breaking_change}")

    if body_parts:
        lines.append("")
        lines.extend(body_parts)

    return "\n".join(lines).strip() + "\n"


def apply_git_commit(message: str, cwd: str | None = None) -> None:
    """Create a Git commit with the generated message."""

    subprocess.run(
        ["git", "commit", "-F", "-"],
        cwd=cwd,
        input=message,
        text=True,
        check=True,
    )


def generate_commit_message(
    *,
    provider: Provider,
    model: str | None,
    staged: bool,
    max_chars: int,
    message_length: CommitMessageLength,
    cwd: str | None = None,
) -> CommitMessage:
    """Generate a commit message from the current repository diff."""

    ensure_git_repo(cwd)
    diff = trim_diff(get_commit_diff(staged=staged, cwd=cwd), max_chars)
    selected_model = model or get_configured_model(provider) or default_model(provider)
    raw_text = call_litellm(
        model=selected_model,
        api_key=get_api_key(provider),
        provider=provider,
        system_prompt=SYSTEM_PROMPT,
        user_prompt=COMMIT_USER_PROMPT.format(
            diff=diff,
            message_length=message_length,
        ),
    )
    return parse_commit_message(raw_text)

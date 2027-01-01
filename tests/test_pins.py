"""The tools that CI and the hooks fetch: each is pinned where Dependabot can raise it."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_each_hook_repository_is_pinned_to_a_commit() -> None:
    config = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    revisions = re.findall(r"^    rev: (.+)", config, flags=re.MULTILINE)

    assert len(revisions) == config.count("- repo: https://")
    # The comment is how Dependabot tells the version, and `pre-commit autoupdate` without
    # `--freeze` would write a tag.
    assert all(re.fullmatch(r"[0-9a-f]{40}  # frozen: v[\d.]+", each) for each in revisions)


def test_each_workflow_installs_the_uv_that_the_dockerfile_names() -> None:
    # Without a version the step installs the newest, and nothing says so.
    workflows = [file.read_text("utf-8") for file in (ROOT / ".github/workflows").glob("*.yml")]
    steps = [
        step
        for workflow in workflows
        for step in re.split(r"^      - ", workflow, flags=re.MULTILINE)
        if "astral-sh/setup-uv@" in step
    ]

    assert len(steps) >= 3
    assert all("version: ${{ steps.uv.outputs.version }}" in step for step in steps)

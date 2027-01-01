"""The tools that CI and the hooks fetch: each is pinned where Dependabot can raise it."""

import re
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).parents[1]

# The step that fills in `steps.uv.outputs.version`, or stops the job.
READS_UV = re.compile(
    r"^ *id: uv\n *run: >-\n"
    r" *sed .*/uv:.*version=.* Dockerfile\n"
    r' *\| grep .* >> "\$GITHUB_OUTPUT"$',
    flags=re.MULTILINE,
)


def test_each_hook_repository_is_pinned_to_a_commit() -> None:
    config = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    revisions = re.findall(r"^    rev: (.+)", config, flags=re.MULTILINE)

    assert len(revisions) == config.count("- repo: https://")
    # The comment is how Dependabot tells the version, and `pre-commit autoupdate` without
    # `--freeze` would write a tag.
    assert all(re.fullmatch(r"[0-9a-f]{40}  # frozen: v[\d.]+", each) for each in revisions)


def test_the_gitleaks_hook_is_the_version_that_ci_installs() -> None:
    config = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    hook = re.findall(r"/gitleaks\n    rev: \w+  # frozen: v([\d.]+)\n", config)
    job = re.findall(r"Install gitleaks\n +env:\n +VERSION: ([\d.]+)\n", workflow)

    assert len(hook) == 1
    # `pre-commit autoupdate` without `--repo` moves the hook alone.
    assert hook == job


def test_each_workflow_installs_the_uv_that_the_dockerfile_names() -> None:
    # Without a version the step installs the newest, and nothing says so.
    workflows = [file.read_text("utf-8") for file in (ROOT / ".github/workflows").glob("*.yml")]
    steps = [
        (before, step)
        for workflow in workflows
        for before, step in pairwise(re.split(r"^      - ", workflow, flags=re.MULTILINE))
        if "astral-sh/setup-uv@" in step
    ]

    assert len(steps) >= 3
    assert all("version: ${{ steps.uv.outputs.version }}" in step for _, step in steps)
    # That is empty, which counts as no version, unless the step before has read the Dockerfile.
    assert all(READS_UV.search(before) for before, _ in steps)

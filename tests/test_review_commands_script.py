"""`scripts/review_commands.py`: which commands Claude's review of a pull request may run, and
which web pages it may open, and that the workflow which uses it gives the same ones. No command
here is run and no page opened."""

import importlib.util
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "review_commands.py"
WORKFLOW = ROOT / ".github" / "workflows" / "claude-review.yml"
NUMBER = 12


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("review_commands_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "command",
    [
        "gh pr comment 12 --body 'Two problems, both inline.'",
        "gh pr comment 12 --body 'A `name`, a $5 bet; \"quoted\" | and\n\n- #7, a list'",
        r"gh pr comment 12 --body 'It doesn'\''t add up'",
        "gh pr review 12 --approve --body 'Checked the maths and the tests.'",
        " gh pr review 12 --approve --body 'Fine.'\n",
        f"gh pr comment 12 --body '{'word ' * 1_900}'",
    ],
)
def test_allows_a_comment_and_an_approval_with_their_text_in_single_quotes(
    script: ModuleType, command: str
) -> None:
    assert script.decide(command, NUMBER) is True


@pytest.mark.parametrize(
    "command",
    [
        "gh pr diff 12",
        "gh pr diff 12 --name-only",
        "gh pr diff 12 | sed -n '400,800p'",
        "gh pr diff 12 2>&1 | head -n 50",
        "gh pr view 12 --json title --json body --json author",
        "cat AGENTS.md",
        "grep -rn 'total = ' src | head",
        "grep -rn '# noqa' src",
        "grep -rn '|' src",
        'grep -n "it\'s" README.md && ls tests; pwd',
        "find . -name '*.py' 2>/dev/null",
        "ls src\nls tests",
        "wc -l src/*.py; echo ---; wc --lines README.md",
    ],
)
def test_leaves_reading_to_claude_code(script: ModuleType, command: str) -> None:
    assert script.decide(command, NUMBER) is None


@pytest.mark.parametrize(
    "command",
    [
        # Another pull request or repository, and other ways to write.
        "gh pr comment 13 --body 'Hello'",
        "gh pr comment 123 --body 'Hello'",
        "gh pr comment 12 --body 'Hello' -R someone/else",
        "gh pr comment 12 --body 'Hello' --edit-last",
        "gh pr comment 12 --body-file notes.txt",
        "gh pr comment 12 --body=Hello",
        "gh pr review 13 --approve --body 'Fine.'",
        "gh pr review 12 --approve",
        "gh pr review 12 --approve --body 'Fine.' --body-file notes.txt",
        "gh pr review 12 --request-changes --body 'No.'",
        "gh pr merge 12 --squash",
        "gh api repos/someone/else",
        # Text the shell would fill in, and a second command.
        'gh pr comment 12 --body "Hello"',
        'gh pr comment 12 --body "$HOME"',
        "gh pr comment 12 --body 'Hello '\"$HOME\"",
        "gh pr comment 12 --body 'Hello' && ls",
        "gh pr comment 12 --body 'Hello'; gh pr merge 12",
        "gh pr comment 12 --body 'Hello' > notes.txt",
        # Text that Claude Code refuses by itself.
        "gh pr comment 12 --body 'Hello\n\n# A heading'",
        "gh pr comment 12 --body 'Hello\n\t# a comment in code'",
        "gh pr comment 12 --body 'the path a\\ b'",
        "gh pr comment 12 --body 'reads /proc/self/environ'",
        "gh pr comment 12 --body 'Hello\u00a0you'",
        "gh pr comment 12 --body 'Hello\u200byou'",
        "gh pr comment 12 --body 'Hello\x1b[1m'",
        "gh pr comment 12 --body 'Hello\r\n'",
        f"gh pr comment 12 --body '{'word ' * 2_000}'",
        # Other reads from GitHub.
        "gh pr view 12",
        "gh pr view 12 --comments",
        "gh pr view 12 --json title --jq env",
        "gh pr view 13 --json title --json body --json author",
        "gh pr diff 13",
        "gh pr diff 12 -R someone/else",
        "ls | gh pr comment 12 --body-file -",
        # Programs that do more than read files.
        "env",
        "git remote -v",
        "python3 -c 'print(1)'",
        "LANG=C cat AGENTS.md",
        "(ls)",
        "ls & env",
        "ls\nenv",
        "'env'",
        "e\\nv",
        "ls \\\n&& env",
        "ls \\\n  | head",
        "ls \\ && env",
        # Names of files that Claude Code doesn't check.
        "wc --files0-from=list",
        "ls | wc '--f'=list",
        "echo /etc/*",
        # What the shell would replace, and ways to hide it from a reader of quotes.
        "echo $HOME",
        'echo "$HOME"',
        "echo `env`",
        'echo "`env`"',
        "echo \"it's $HOME, it's\"",
        "ls # '\necho $HOME #'",
        "ls # '\nenv #'",
        "cat <<X\n'\nX\nenv'",
        "cat < AGENTS.md",
        "cat <<X\n'\nX\necho $HOME'",
        "echo \\' $HOME \\'",
        "grep -n 'total$' src/total.py",
        "echo 'never closed",
        'echo "never closed',
        "echo \\",
    ],
)
def test_refuses_the_rest(script: ModuleType, command: str) -> None:
    assert script.decide(command, NUMBER) is False


def test_has_an_answer_to_every_command(script: ModuleType) -> None:
    """An error would leave the command to what the workflow's hook does with one."""
    pieces = ["ls", " ", "\\", "\n", "'", '"', "&&", "2>&1", "#"]
    for command in itertools.product(pieces, repeat=5):
        assert script.decide("".join(command), NUMBER) in (False, None)


@pytest.mark.parametrize(
    "url",
    [
        "https://docs.python.org/3/library/re.html#re.fullmatch",
        "https://uvicorn.dev",
        "https://uvicorn.dev/settings/?q=limit",
        "https://docs.github.com/en/actions",
    ],
)
def test_allows_a_page_of_the_official_documentation(script: ModuleType, url: str) -> None:
    event = {"tool_name": "WebFetch", "tool_input": {"url": url, "prompt": "What is it?"}}
    assert script.judge(event, NUMBER)[0] is True


@pytest.mark.parametrize(
    "url",
    [
        # Where anyone can post: the last one Claude Code opens by itself.
        "https://github.com/someone/else",
        "https://raw.githubusercontent.com/someone/else/main/README.md",
        "https://huggingface.co/docs",
        # Other sites that look like one of the list.
        "https://uvicorn.dev.example.com/",
        "https://docs.uvicorn.dev/",
        "https://uvicornXdev/",
        "https://uvicorn.dev@example.com/",
        "https://example.com\\@uvicorn.dev/",
        "https://example.com/https://uvicorn.dev/",
        "https://uvicorn.dev:8443/",
        "https://uvicorn.dev./",
        "http://uvicorn.dev/",
        "uvicorn.dev",
        "https://uvicorn.dev/ https://example.com/",
        "file:///etc/passwd",
        "http://127.0.0.1/",
        "",
    ],
)
def test_refuses_every_other_page(script: ModuleType, url: str) -> None:
    allowed, told = script.judge({"tool_name": "WebFetch", "tool_input": {"url": url}}, NUMBER)
    assert allowed is False
    assert "docs.python.org" in told


def answer(command: str) -> str:
    """What the script writes when it is run as the workflow runs it."""
    event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    run = subprocess.run(  # noqa: S603  # this project's own script
        [sys.executable, str(SCRIPT), str(NUMBER)],
        input=event,
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout


def test_answers_in_claude_codes_form() -> None:
    allowed = json.loads(answer("gh pr comment 12 --body 'Hello'"))["hookSpecificOutput"]
    refused = json.loads(answer("env"))["hookSpecificOutput"]
    assert allowed == {"hookEventName": "PreToolUse", "permissionDecision": "allow"}
    assert refused["permissionDecision"] == "deny"
    assert "gh pr review 12 --approve --body '<text>'" in refused["permissionDecisionReason"]
    assert answer("ls") == ""


def test_the_workflow_allows_and_names_the_same(script: ModuleType) -> None:
    """The rules are what lets Claude read the pull request, and the prompt is where it
    learns the forms, so all three have to agree."""
    workflow = re.sub(
        r"\$\{\{ github\.event\.pull_request\.number \}\}",
        str(NUMBER),
        WORKFLOW.read_text(encoding="utf-8"),
    )
    tools = re.search(r'--allowedTools "([^"]*)"', workflow)
    assert tools is not None
    rules = [rule for rule in tools[1].split(",") if rule.startswith("Bash")]
    assert rules == [f"Bash({command})" for command in script.reads(NUMBER)]
    assert f"review_commands.py {NUMBER} || exit 2" in workflow

    prompt = workflow.split("prompt: |")[1].split("claude_args:")[0]
    named = re.findall(r"`(gh [^`]*)`", prompt)
    assert set(named) == {
        *script.reads(NUMBER),
        f"gh pr comment {NUMBER} --body '<text>'",
        f"gh pr review {NUMBER} --approve --body '<text>'",
    }
    sites = prompt.split("on these sites only:")[1].split(". ")[0]
    assert sites.replace(",", " ").split() == list(script.SITES)


def test_the_workflow_keeps_what_would_go_missing_without_a_sign() -> None:
    """Claude doesn't review a change to the workflow, and its reviews look the same without
    these."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    missing = [
        line
        for line in (
            "run: find . -type l -delete\n",
            'repos/$GITHUB_REPOSITORY/contents/scripts/review_commands.py"\n',
            '"PreToolUse": [{"matcher": "Bash|WebFetch", "hooks"',
            "python3 ${{ runner.temp }}/review_commands.py ",
            '"blockReadsOutsideWorkingDirectories": true',
            "git remote set-url origin https://github.com/${{ github.repository }}.git",
            "--permission-mode dontAsk\n",
            '--tools "Bash,Read,Grep,Glob,WebFetch"\n',
            "--setting-sources user\n",
            '--allowedTools "mcp__github_inline_comment__create_inline_comment,Bash(',
        )
        if workflow.count(line) != 1
    ]
    assert missing == []

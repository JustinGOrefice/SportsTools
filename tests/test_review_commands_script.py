"""`scripts/review_commands.py`: which commands Claude's review of a pull request may run,
and that the workflow which uses it gives the same forms. No command here is run."""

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
        # What the shell would replace, and ways to hide it from a reader of quotes.
        "echo $HOME",
        'echo "$HOME"',
        "echo `env`",
        'echo "`env`"',
        "echo \"it's $HOME, it's\"",
        "ls # '\necho $HOME #'",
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


def test_the_workflow_allows_and_names_the_same_commands(script: ModuleType) -> None:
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

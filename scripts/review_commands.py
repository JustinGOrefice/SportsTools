"""Decide which shell commands Claude's review of a pull request may run, and which web pages
it may open.

.github/workflows/claude-review.yml runs main's copy of this file before each command and
page, as a Claude Code `PreToolUse` hook, with the pull request's number as its argument. It
answers a command in one of three ways:

- The two commands that write to GitHub, a comment on the pull request and its approval, are
  allowed in one exact form each: this pull request's number, and the text in single quotes,
  which the shell passes on as written.
- What reads the pull request from GitHub, in the forms the workflow's own rules allow, and
  commands that read or filter text get no answer: Claude Code decides, by those rules and in
  a mode that refuses whatever is neither allowed by them nor read-only.
- Everything else is refused, and Claude is told which forms are allowed.

A page is allowed if it is in the official documentation of what the project uses, listed here,
and refused if not. Claude Code opens some sites without being told to, ones where anyone
can post among them, so a rule in the workflow would not be enough.

Should this script fail, the workflow's hook refuses the command or the page.

It uses only the standard library and nothing newer than Python 3.12, because it runs on the
Python of GitHub's runner and not on the project's.
"""

import json
import re
import shlex
import sys
from typing import Any

# Text in single quotes, with '\'' for an apostrophe.
LITERAL = r"'[^']*'(?:\\''[^']*')*"

# What Claude Code 2.1 refuses in any command, whatever this script answers, and without
# saying why: a line that starts with #, a backslash before a space or a new line, /proc/,
# spaces other than the plain one, control and invisible characters, and a long command.
UNFIT = re.compile(r"\n\s*#|\\\s|/proc/|[^\S \t\n]|[\x00-\x08\x0e-\x1f\x7f\u200b\ufeff]")
LONGEST = 9_900

# A command up to its next quoted text, character or operator. What the shell would replace
# ($, backticks and braces), a comment, a group, and a file to read from or write to match
# nothing outside quotes. Only errors may be sent on: into what the command prints, or nowhere.
PIECE = re.compile(
    r"""(?P<text> \ 2>(?:&1|/dev/null)(?![^\ |&;\n])
      | '[^']*' | "(?:[^"\\$`]|\\.)*" | \\. | [^'"\\$`\#<>(){}|&;\n] )
      | (?P<next> [|&;\n] )""",
    re.VERBOSE | re.DOTALL,
)
ERRORS = re.compile(r" 2>(?:&1|/dev/null)$")

# What the shell still replaces after that is ~, always with a folder, and a pattern for file
# names. Where such a pattern could become an option, by a file that is named like one, it is
# refused: at the start of a word, and in the name of an option.
QUOTED = re.compile(r"""'[^']*'|"(?:[^"\\]|\\.)*"|\\.""", re.DOTALL)
LOOSE = re.compile(r"(?:^|\s)(?:-[^\s=*?\[]*)?[*?\[]")

# What may start a command, or a part of one after a pipe or `&&`.
READERS = "cat cut diff echo find grep head ls nl pwd rg sed sort stat tail tr true uniq wc"

# What may follow the ones that can do more than read what they are given: run a program, write
# a file, or read files that only another file names. Each argument comes after a \0 here.
FILE = r"\0(?!-)[^\0]*"
ARGUMENTS = {
    "echo": r"(?:\0[^\0*?\[]*)*",
    "find": r"(?:\0(?!-(?:exec|ok|del|rm|fprint|fls|files0))[^\0]*)*",
    "grep": r"(?:\0(?!--(?:filter|pager|view|save|config|decompress))[^\0]*)*",
    "rg": r"(?:\0(?!--(?:pre|hostname|search-zip)|-[a-zA-Z]*z)[^\0]*)*",
    "sed": rf"\0-n\0\d+(?:,\d+)?p(?:{FILE})*",
    "sort": rf"(?:\0-(?:[bdfghiMnrRsuVz]+|[kt][^\0]*)|{FILE})*",
    "tail": r"(?:\0(?!-[a-zA-Z0-9]*[fF]|--(?:f|pid|retry))[^\0]*)*",
    "uniq": r"(?:\0-[cdiu]+)*",
    "wc": rf"(?:\0-[clmwL]+|{FILE})*",
}

# Official documentation only. Where a site also has pages that others can fill, such as a forum,
# a search or a playground, it is the part that has none. A * stands for one name.
PAGES = (
    "caddyserver.com/docs/",
    "cli.github.com/manual/",
    "code.claude.com/docs/",
    "cryptography.io/en/",
    "developer.mozilla.org/en-US/docs/",
    "docs.astral.sh/",
    "docs.docker.com/",
    "docs.github.com/en/",
    "docs.polars.io/",
    "docs.pytest.org/en/",
    "docs.python.org/3/",
    "fastapi.tiangolo.com/",
    "mypy.readthedocs.io/en/",
    "nflreadpy.nflverse.com/",
    "oxc.rs/docs/",
    "pydantic.dev/docs/",
    "react.dev/",
    "sqlite.org/*.html",
    "starlette.dev/",
    "testing-library.com/docs/",
    "uvicorn.dev/",
    "vite.dev/",
    "vitest.dev/",
    "www.python-httpx.org/",
    "www.typescriptlang.org/docs/",
)
# Nothing after that leads back up, and before it there is only the site, so that no two readers
# of an address can take it for different ones.
PAGE = re.compile(
    rf"https://(?:{'|'.join(re.escape(page).replace(r'\*', r'[\w-]+') for page in PAGES)})"
    r"(?:(?!\.\.|%2[eE]|\\)\S)*"
)


def writes(number: int) -> re.Pattern[str]:
    """The two commands that may write to GitHub, for this pull request only."""
    return re.compile(rf"gh pr (?:comment {number}|review {number} --approve) --body {LITERAL}")


def reads(number: int) -> tuple[str, ...]:
    """What may be read from GitHub: the change, and its title, text and author."""
    return (
        f"gh pr diff {number}",
        f"gh pr diff {number} --name-only",
        f"gh pr view {number} --json title --json body --json author",
    )


def refusal(number: int) -> str:
    """What Claude is told when a command is refused."""
    gh = [
        *reads(number),
        f"gh pr comment {number} --body '<text>'",
        f"gh pr review {number} --approve --body '<text>'",
    ]
    return (
        f"This review may not run that. From gh, only these, exactly: {'; '.join(gh)}. "
        "The text goes in single quotes, with '\\'' for an apostrophe, and nothing follows it. "
        f"Otherwise only commands that read files in the working directory: {READERS}; with no "
        "$ in them, no backtick, #, <, >, parenthesis or brace outside quotes (2>&1 and "
        "2>/dev/null are fine), no pattern for file names at the start of a word (./*.md, or "
        "'*.md' in quotes for find and grep), and no option that runs a program, writes, follows "
        "a file or reads a list of files; sed only as sed -n '1,400p'. In all of them: no line "
        "that starts with #, no backslash before a space or a new line, no /proc/, only plain "
        "spaces, no invisible "
        f"characters, and {LONGEST} characters at most."
    )


def parts(command: str) -> list[str] | None:
    """`command` split at each pipe, `&&`, `;` or new line, or None if it can't be told what
    the shell would run."""
    found = [""]
    at = 0
    while at < len(command):
        piece = PIECE.match(command, at)
        if piece is None:
            return None
        if piece["next"]:
            found.append("")
        else:
            found[-1] += piece["text"]
        at = piece.end()
    return [ERRORS.sub("", part.strip()) for part in found if part.strip()]


def unquoted(quoted: re.Match[str]) -> str:
    """A quoted text as the shell has it, but for what would mean something without the quotes."""
    return re.sub(r"[*?\[\s]", "_", "".join(shlex.split(quoted[0])))


def reading(part: str, number: int) -> bool:
    """Whether one part of a command only reads what the review may see."""
    if part in reads(number):
        return True
    if LOOSE.search(QUOTED.sub(unquoted, part)):
        return False
    program, *arguments = shlex.split(part)
    may_follow = ARGUMENTS.get(program, r"(?:\0[^\0]*)*")
    given = "".join(f"\0{argument}" for argument in arguments)
    return program in READERS.split() and re.fullmatch(may_follow, given) is not None


def decide(command: str, number: int) -> bool | None:
    """True to allow the command, False to refuse it, None to leave it to Claude Code."""
    if len(command) > LONGEST or UNFIT.search(command):
        return False
    if writes(number).fullmatch(command.strip()):
        return True
    # Claude Code takes some of the patterns that end in $ for something the shell replaces.
    split = None if "$" in command else parts(command)
    if split is None or not all(reading(part, number) for part in split):
        return False
    return None


def judge(event: dict[str, Any], number: int) -> tuple[bool | None, str]:
    """The answer to a command or a page, and what Claude is told if it is refused."""
    if event["tool_name"] == "WebFetch":
        told = f"This review may open only pages under https:// and one of: {', '.join(PAGES)}"
        return PAGE.fullmatch(event["tool_input"]["url"]) is not None, told
    return decide(event["tool_input"]["command"], number), refusal(number)


def main() -> None:
    """Answer one `PreToolUse` event, read from standard input."""
    allowed, told = judge(json.load(sys.stdin), int(sys.argv[1]))
    if allowed is None:
        return
    answer = {"hookEventName": "PreToolUse", "permissionDecision": "allow" if allowed else "deny"}
    if not allowed:
        answer["permissionDecisionReason"] = told
    sys.stdout.write(json.dumps({"hookSpecificOutput": answer}))


if __name__ == "__main__":
    main()

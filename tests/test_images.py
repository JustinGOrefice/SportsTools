"""The container images the server runs: each of another project's is pinned to its digest."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
PINNED = re.compile(r"[\w./-]+:\d+\.\d+\.\d+@sha256:[0-9a-f]{64}")
# Built again under the same tag with Debian's security fixes, which the server's update takes:
# the Dockerfile says why they have no pin.
REBUILT = re.compile(r"(python|node):\d+(\.\d+)?-slim")


def images(file: str, line: str) -> list[str]:
    """The image each line of a file names, by the pattern of such a line."""
    return re.findall(line, (ROOT / file).read_text(encoding="utf-8"), flags=re.MULTILINE)


def test_each_image_in_the_dockerfile_is_pinned_or_built_again_under_its_tag() -> None:
    found = images("Dockerfile", r"^FROM (\S+)")

    assert [image for image in found if not REBUILT.fullmatch(image)] == [
        image for image in found if PINNED.fullmatch(image)
    ]
    assert len(found) == 3


def test_each_image_of_another_project_in_the_compose_file_is_pinned() -> None:
    others = set(images("deploy/compose.yaml", r"^\s+image: (\S+)")) - {"sportstools"}

    assert len(others) == 1
    assert all(PINNED.fullmatch(image) for image in others)

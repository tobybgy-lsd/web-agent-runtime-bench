from __future__ import annotations

import argparse
import re
import subprocess
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TAG_PATTERN = re.compile(r"^v(?P<version>\d+\.\d+\.\d+)$")


def validate_release_identity(tag: str, root: Path = ROOT) -> str:
    match = TAG_PATTERN.fullmatch(tag.strip())
    if not match:
        raise ValueError("Release tag must use vMAJOR.MINOR.PATCH")

    tagged_head = subprocess.run(
        ["git", "tag", "--points-at", "HEAD"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    if tag not in tagged_head:
        raise ValueError(f"Checked-out HEAD is not tagged with {tag}")

    with (root / "pyproject.toml").open("rb") as handle:
        project_version = str(tomllib.load(handle)["project"]["version"])
    tag_version = match.group("version")
    if project_version != tag_version:
        raise ValueError(
            f"pyproject version {project_version} does not match tag {tag}"
        )
    return project_version


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    version = validate_release_identity(args.tag)
    print(f"release identity verified: tag={args.tag}, version={version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Verify the release PR against the first parent of its merge commit."""

import os
import re
import subprocess
import tomllib
from pathlib import Path

from packaging.version import Version


def validate(branch: str, before: dict[str, str], after: dict[str, str]) -> None:
    if before.keys() != after.keys() or after.keys() != {"pyproject.toml", "uv.lock"}:
        raise ValueError("A release PR must change only pyproject.toml and uv.lock")
    old = tomllib.loads(before["pyproject.toml"])["project"]["version"]
    new = tomllib.loads(after["pyproject.toml"])["project"]["version"]
    if Version(new) <= Version(old):
        raise ValueError("The release version must increase")
    pattern = rf"release/v{re.escape(new)}-[1-9][0-9]*-[1-9][0-9]*"
    if not re.fullmatch(pattern, branch) or new != str(Version(new)):
        raise ValueError("Release branch and project version do not match")
    for path, original in before.items():
        prefix = 'name = "ghpi"\n' if path == "uv.lock" else ""
        expected = original.replace(
            f'{prefix}version = "{old}"\n', f'{prefix}version = "{new}"\n', 1
        )
        if expected == original or after[path] != expected:
            raise ValueError(f"Unexpected changes in {path}")


if __name__ == "__main__":
    files = subprocess.check_output(
        ["git", "diff", "--name-only", "HEAD^1", "HEAD"], text=True
    ).splitlines()
    if set(files) != {"pyproject.toml", "uv.lock"}:
        raise SystemExit(f"Unexpected release diff: {files}")
    validate(
        os.environ["GITHUB_HEAD_REF"],
        {
            p: subprocess.check_output(["git", "show", f"HEAD^1:{p}"], text=True)
            for p in files
        },
        {p: Path(p).read_text(encoding="utf-8") for p in files},
    )

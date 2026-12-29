"""Build and verify ghpi's GitHub Pages site."""

import os
from pathlib import Path

import httpx2

import ghpi


def build_site(
    repository: str,
    output_dir: Path,
    *,
    token: str | None = None,
    release_tag: str | None = None,
    client: httpx2.Client | None = None,
) -> None:
    index = output_dir / "simple"
    ghpi.build(repository, output_dir=index, token=token, client=client)

    page = index / "ghpi/index.html"
    if not page.is_file():
        raise ValueError("No published ghpi distributions found")
    if release_tag:
        version = release_tag.removeprefix("v")
        html = page.read_text(encoding="utf-8")
        for suffix in ("-py3-none-any.whl", ".tar.gz"):
            filename = f"ghpi-{version}{suffix}"
            if f">{filename}</a>" not in html:
                raise ValueError(f"Missing distribution in the index: {filename}")

    (output_dir / "index.html").write_text(
        '<!doctype html><title>ghpi</title><a href="simple/">Simple index</a>\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    build_site(
        os.environ["GITHUB_REPOSITORY"],
        Path("site"),
        token=os.environ["GITHUB_TOKEN"],
        release_tag=os.environ.get("RELEASE_TAG"),
    )

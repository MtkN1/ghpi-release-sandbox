import re
from collections.abc import Iterator
from contextlib import nullcontext
from typing import NotRequired, TypedDict

import httpx2
from pydantic import TypeAdapter, ValidationError

from .distribution import Distribution


class Asset(TypedDict):
    name: str
    browser_download_url: str
    state: str
    digest: NotRequired[str | None]


class Release(TypedDict):
    draft: bool
    assets: list[Asset]


_releases = TypeAdapter(list[Release])


def list_releases(
    repository: str,
    *,
    token: str | None = None,
    client: httpx2.Client | None = None,
) -> Iterator[Release]:
    """Yield published releases, including prereleases, across all pages."""
    if not re.fullmatch(r"[\w-]+/(?!\.{1,2}$)[\w.-]+", repository, re.ASCII):
        raise ValueError("Expected a repository in the form 'owner/repo'")

    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    url = httpx2.URL(f"https://api.github.com/repos/{repository}/releases?per_page=100")
    with httpx2.Client() if client is None else nullcontext(client) as http:
        while True:
            response = http.get(url, headers=headers)
            response.raise_for_status()
            for release in _releases.validate_json(response.content, extra="allow"):
                if not release["draft"]:
                    yield release

            next_page = response.links.get("next")
            if not next_page:
                return
            url = response.url.join(next_page["url"])
            if url.scheme != "https" or url.host != "api.github.com" or url.port:
                raise ValueError("Unexpected GitHub pagination origin")


def iter_distributions(release: Release) -> Iterator[Distribution]:
    """Select uploaded distribution files from a GitHub release."""
    for asset in release["assets"]:
        if asset["state"] != "uploaded":
            continue
        algorithm, _, digest = (asset.get("digest") or "").partition(":")
        try:
            distribution = Distribution(
                filename=asset["name"],
                url=asset["browser_download_url"],
                sha256=digest if algorithm == "sha256" else None,
            )
        except ValidationError as exc:
            # Filename parsing runs in __post_init__. Propagate field errors
            # such as a malformed SHA-256 instead of silently dropping a file.
            if any(error["loc"] for error in exc.errors()):
                raise
            continue
        yield distribution


def list_distributions(
    repository: str,
    *,
    token: str | None = None,
    client: httpx2.Client | None = None,
) -> Iterator[Distribution]:
    """Yield distributions without downloading the release assets."""
    for release in list_releases(repository, token=token, client=client):
        yield from iter_distributions(release)

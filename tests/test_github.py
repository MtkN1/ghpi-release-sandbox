from pathlib import Path

import httpx2
import pytest
from pydantic import ValidationError

import ghpi
from ghpi.github import Asset, list_distributions, list_releases

FIRST = "https://api.github.com/repos/owner/repo/releases?per_page=100"
SECOND = "https://api.github.com/repositories/42/releases?per_page=100&page=2"


class FakeGitHub(httpx2.BaseTransport):
    def __init__(self, pages: dict[str, httpx2.Response]):
        self.pages = pages
        self.requests: list[httpx2.Request] = []

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.pages[str(request.url)]


def asset(name: str, *, state: str = "uploaded", digest: str | None = None) -> Asset:
    return {
        "name": name,
        "state": state,
        "browser_download_url": f"https://github.com/owner/repo/releases/download/v1/{name}",
        "digest": digest,
    }


def test_build_from_paginated_releases(tmp_path: Path):
    sha256 = "ab" * 32
    wheel = asset("My_Pkg-1.0-py3-none-any.whl", digest=f"sha256:{sha256}")
    source = asset("my_pkg-2.0rc1.tar.gz")
    github = FakeGitHub(
        {
            FIRST: httpx2.Response(
                200,
                headers={"Link": f'<{SECOND}>; rel="next", <{SECOND}>; rel="last"'},
                json=[
                    {"draft": True, "assets": [asset("draft-1.tar.gz")]},
                    {"draft": False, "assets": [wheel, asset("README.txt")]},
                ],
            ),
            SECOND: httpx2.Response(
                200,
                headers={"Link": f'<{FIRST}>; rel="prev"'},
                json=[{"draft": False, "prerelease": True, "assets": [source]}],
            ),
        }
    )
    with httpx2.Client(transport=github) as client:
        ghpi.build("owner/repo", token="test-token", output_dir=tmp_path, client=client)
        assert not client.is_closed

    assert [str(r.url) for r in github.requests] == [FIRST, SECOND]
    for request in github.requests:
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer test-token"
        assert request.headers["Accept"] == "application/vnd.github+json"

    root = (tmp_path / "index.html").read_text()
    assert '<a href="my-pkg/">my-pkg</a>' in root
    assert root.count("<a ") == 1
    page = (tmp_path / "my-pkg/index.html").read_text()
    assert f'{wheel["browser_download_url"]}#sha256={sha256}"' in page
    assert f'href="{source["browser_download_url"]}"' in page
    assert page.count("<a ") == 2


def test_skip_incomplete_and_unrecognized_files():
    assets = [
        asset("example-1.tar.gz", state="starter"),
        asset("invalid.whl"),
        asset("notes.zip"),
        asset("example-1.zip"),
    ]
    github = FakeGitHub(
        {FIRST: httpx2.Response(200, json=[{"draft": False, "assets": assets}])}
    )
    with httpx2.Client(transport=github) as client:
        files = list(list_distributions("owner/repo", client=client))
    assert [file.filename for file in files] == ["example-1.zip"]
    assert "Authorization" not in github.requests[0].headers


def test_failed_fetch_preserves_previous_index(tmp_path: Path):
    github = FakeGitHub(
        {
            FIRST: httpx2.Response(
                200,
                headers={"Link": f'<{SECOND}>; rel="next"'},
                json=[{"draft": False, "assets": [asset("new-1.tar.gz")]}],
            ),
            SECOND: httpx2.Response(403),
        }
    )
    index = tmp_path / "index.html"
    index.write_text("previous")
    with (
        httpx2.Client(transport=github) as client,
        pytest.raises(httpx2.HTTPStatusError),
    ):
        ghpi.build("owner/repo", output_dir=tmp_path, client=client)
    assert index.read_text() == "previous"
    assert not (tmp_path / "new").exists()


def test_reject_cross_origin_pagination():
    headers = {"Link": '<https://example.com/releases>; rel="next"'}
    github = FakeGitHub({FIRST: httpx2.Response(200, headers=headers, json=[])})
    with (
        httpx2.Client(transport=github) as client,
        pytest.raises(ValueError, match="origin"),
    ):
        list(list_releases("owner/repo", token="test-token", client=client))
    assert len(github.requests) == 1


def test_invalid_repository_fails_before_fetch():
    github = FakeGitHub({})
    with (
        httpx2.Client(transport=github) as client,
        pytest.raises(ValueError, match="owner/repo"),
    ):
        list(list_releases("repo", client=client))
    assert not github.requests


def test_validate_release_payload():
    github = FakeGitHub({FIRST: httpx2.Response(200, json=[{"draft": False}])})
    with (
        httpx2.Client(transport=github) as client,
        pytest.raises(ValidationError, match="assets"),
    ):
        list(list_releases("owner/repo", client=client))


def test_invalid_digest_is_not_silently_skipped():
    release = {"draft": False, "assets": [asset("pkg-1.zip", digest="sha256:bad")]}
    github = FakeGitHub({FIRST: httpx2.Response(200, json=[release])})
    with (
        httpx2.Client(transport=github) as client,
        pytest.raises(ValidationError, match="sha256"),
    ):
        list(list_distributions("owner/repo", client=client))

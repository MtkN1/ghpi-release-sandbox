from pathlib import Path

import httpx2
import pytest

from scripts.pages import build_site
from tests.fakes import FakeGitHub, asset

WHEEL = "ghpi-1.0-py3-none-any.whl"
SDIST = "ghpi-1.0.tar.gz"


def releases(*filenames: str) -> FakeGitHub:
    release = {"draft": False, "assets": [asset(name) for name in filenames]}
    url = "https://api.github.com/repos/owner/repo/releases?per_page=100"
    return FakeGitHub({url: httpx2.Response(200, json=[release])})


def test_build_site_for_release(tmp_path: Path):
    github = releases(WHEEL, SDIST)
    with httpx2.Client(transport=github) as client:
        build_site(
            "owner/repo", tmp_path, token="test", release_tag="v1.0", client=client
        )

    assert github.requests[0].headers["Authorization"] == "Bearer test"
    assert 'href="simple/"' in (tmp_path / "index.html").read_text()
    assert 'href="ghpi/"' in (tmp_path / "simple/index.html").read_text()


def test_manual_rebuild_without_a_tag(tmp_path: Path):
    with httpx2.Client(transport=releases(WHEEL)) as client:
        build_site("owner/repo", tmp_path, release_tag="", client=client)
    assert WHEEL in (tmp_path / "simple/ghpi/index.html").read_text()


@pytest.mark.parametrize(("present", "missing"), [(WHEEL, SDIST), (SDIST, WHEEL)])
def test_reject_incomplete_release(tmp_path: Path, present: str, missing: str):
    github = releases(present, "ghpi-0.9.tar.gz")
    with httpx2.Client(transport=github) as client, pytest.raises(ValueError) as exc:
        build_site("owner/repo", tmp_path, release_tag="v1.0", client=client)
    assert missing in str(exc.value)


def test_reject_empty_index(tmp_path: Path):
    with (
        httpx2.Client(transport=releases()) as client,
        pytest.raises(ValueError, match="No published ghpi distributions"),
    ):
        build_site("owner/repo", tmp_path, client=client)

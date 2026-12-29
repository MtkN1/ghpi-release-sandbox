import json
from hashlib import sha256
from pathlib import Path

import httpx2
import pytest
from packaging.version import Version

from scripts.release import publish

TAG = "v1.2.0rc1"
COMMIT = "a" * 40
WHEEL = "ghpi-1.2.0rc1-py3-none-any.whl"
SDIST = "ghpi-1.2.0rc1.tar.gz"


class ReleaseAPI(httpx2.BaseTransport):
    """In-memory GitHub repository with one annotated tag."""

    def __init__(self):
        self.commit = COMMIT
        self.tag_exists = True
        self.created_tags: list[dict] = []
        self.release: dict = {}
        self.uploads: list[str] = []
        self.interrupt_upload = False
        self.corrupt_digest = False
        self.publications = 0

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix("/repos/owner/repo/")
        if request.url.host == "uploads.github.com":
            assert request.method == "POST" and path == "releases/42/assets"
            assert self.release["draft"]
            name = request.url.params["name"]
            if self.interrupt_upload and self.uploads:
                return httpx2.Response(502)
            self.uploads.append(name)
            digest = sha256(request.content).hexdigest()
            asset = {
                "name": name,
                "state": "uploaded",
                "digest": "sha256:bad" if self.corrupt_digest else f"sha256:{digest}",
            }
            self.release["assets"].append(asset)
            return httpx2.Response(201, json=asset)

        assert request.url.host == "api.github.com"
        match request.method, path:
            case "GET", "git/ref/tags/v1.2.0rc1":
                if not self.tag_exists:
                    return httpx2.Response(404)
                if self.created_tags:
                    obj = {"type": "commit", "sha": self.commit}
                    return httpx2.Response(200, json={"object": obj})
                return httpx2.Response(
                    200, json={"object": {"type": "tag", "sha": "t"}}
                )
            case "POST", "git/refs":
                assert not self.tag_exists
                self.tag_exists = True
                self.created_tags.append(json.loads(request.content))
                obj = {"type": "commit", "sha": self.commit}
                return httpx2.Response(201, json={"object": obj})
            case "GET", "git/tags/t":
                obj = {"type": "commit", "sha": self.commit}
                return httpx2.Response(200, json={"object": obj})
            case "GET", "releases":
                return httpx2.Response(200, json=[self.release] if self.release else [])
            case "POST", "releases":
                assert not self.release
                data = json.loads(request.content)
                assert data["draft"] and data["prerelease"]
                assert data["tag_name"] == TAG and data["target_commitish"] == COMMIT
                self.release = dict(
                    data, id=42, assets=[], html_url="https://example.org"
                )
            case "GET", "releases/42":
                pass
            case "PATCH", "releases/42":
                assert self.release["draft"]
                assert set(self.uploads) == {WHEEL, SDIST}
                self.publications += 1
                self.release.update(json.loads(request.content))
            case _:
                raise AssertionError(request)
        return httpx2.Response(200, json=self.release)


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    for name in (WHEEL, SDIST):
        (tmp_path / name).write_bytes(name.encode())
    return tmp_path


def run_release(api: ReleaseAPI, dist: Path, *, tag: str = TAG, run_id: str = "1"):
    with httpx2.Client(
        base_url="https://api.github.com/repos/owner/repo/", transport=api
    ) as client:
        publish(
            client,
            dist,
            version=Version("1.2.0rc1"),
            tag=tag,
            commit=COMMIT,
            run_id=run_id,
        )


def test_create_tag_once_for_tested_commit(dist: Path):
    api = ReleaseAPI()
    api.tag_exists = False
    run_release(api, dist)
    run_release(api, dist)
    assert api.created_tags == [{"ref": f"refs/tags/{TAG}", "sha": COMMIT}]
    assert api.publications == 1


def test_resume_partial_upload_and_leave_published_release_untouched(dist: Path):
    api = ReleaseAPI()
    api.interrupt_upload = True
    with pytest.raises(httpx2.HTTPStatusError):
        run_release(api, dist)
    assert api.release["draft"]
    assert len(api.uploads) == 1

    api.interrupt_upload = False
    with pytest.raises(ValueError, match="unrelated draft"):
        run_release(api, dist, run_id="2")
    run_release(api, dist)
    run_release(api, dist)
    assert api.uploads == sorted([WHEEL, SDIST])
    assert api.publications == 1
    assert not api.release["draft"]


def test_invalid_digest_leaves_draft_unpublished(dist: Path):
    api = ReleaseAPI()
    api.corrupt_digest = True
    with pytest.raises(ValueError, match="invalid release asset"):
        run_release(api, dist)
    assert api.release["draft"]
    assert not api.publications


def test_invalid_tag_or_artifacts_do_not_create_a_release(dist: Path):
    api = ReleaseAPI()
    with pytest.raises(ValueError, match="Expected tag"):
        run_release(api, dist, tag="v1.2.0")
    api.commit = "b" * 40
    with pytest.raises(ValueError, match="tested commit"):
        run_release(api, dist)
    (dist / SDIST).unlink()
    with pytest.raises(ValueError, match="wheel and sdist"):
        run_release(api, dist)
    assert not api.release

"""Tag the tested commit and publish its verified distributions."""

import os
import tomllib
from hashlib import sha256
from pathlib import Path

import httpx2
from packaging.version import Version


def check_tag(
    client: httpx2.Client, tag: str, commit: str, *, create: bool = False
) -> None:
    response = client.get(f"git/ref/tags/{tag}")
    if create and response.status_code == 404:
        response = client.post(
            "git/refs", json={"ref": f"refs/tags/{tag}", "sha": commit}
        )
    ref = response.raise_for_status().json()["object"]
    while ref["type"] == "tag":  # Dereference annotated tags.
        ref = client.get(f"git/tags/{ref['sha']}").raise_for_status().json()["object"]
    if ref["type"] != "commit" or ref["sha"] != commit:
        raise ValueError(f"{tag} does not point to the tested commit")


def find_release(client: httpx2.Client, tag: str) -> dict | None:
    # The by-tag endpoint only returns published releases.
    page = 1
    while True:
        response = client.get("releases", params={"per_page": 100, "page": page})
        for release in response.raise_for_status().json():
            if release["tag_name"] == tag:
                return release
        if "next" not in response.links:
            return None
        page += 1


def verify_assets(release: dict, expected: dict[str, str]) -> set[str]:
    missing = set(expected)
    for asset in release["assets"]:
        name = asset["name"]
        if (
            name not in missing
            or asset["state"] != "uploaded"
            or asset.get("digest") != expected[name]
        ):
            raise ValueError(f"Unexpected or invalid release asset: {name}")
        missing.remove(name)
    return missing


def publish(
    client: httpx2.Client,
    dist: Path,
    *,
    version: Version,
    tag: str,
    commit: str,
    run_id: str,
) -> None:
    if tag != f"v{version}":
        raise ValueError(f"Expected tag v{version}")
    names = {f"ghpi-{version}-py3-none-any.whl", f"ghpi-{version}.tar.gz"}
    if {p.name for p in dist.iterdir() if not p.name.startswith(".")} != names:
        raise ValueError(f"Expected exactly the ghpi {version} wheel and sdist")
    files = {name: (dist / name).read_bytes() for name in sorted(names)}
    digests = {
        name: f"sha256:{sha256(data).hexdigest()}" for name, data in files.items()
    }

    check_tag(client, tag, commit, create=True)
    draft_name = f"{tag} (workflow run {run_id})"
    release = find_release(client, tag)
    if release is None:
        response = client.post(
            "releases",
            json={
                "tag_name": tag,
                "target_commitish": commit,
                "name": draft_name,
                "draft": True,
                "prerelease": version.is_prerelease,
                "generate_release_notes": True,
            },
        )
        release = response.raise_for_status().json()
    elif not release["draft"]:
        if verify_assets(release, digests):
            raise ValueError("Published release is missing assets")
        print(f"{tag} is already published with the verified assets")
        return

    # Only resume drafts created by a previous attempt of this workflow run.
    if not release["draft"] or release["name"] != draft_name:
        raise ValueError(f"Refusing to modify an unrelated draft for {tag}")
    path = f"releases/{release['id']}"
    upload = client.base_url.join(f"{path}/assets").copy_with(host="uploads.github.com")
    for name in sorted(verify_assets(release, digests)):
        client.post(
            upload,
            params={"name": name},
            headers={"Content-Type": "application/octet-stream"},
            content=files[name],
        ).raise_for_status()

    check_tag(client, tag, commit)
    draft = client.get(path).raise_for_status().json()
    if not draft["draft"] or draft["tag_name"] != tag or draft["name"] != draft_name:
        raise ValueError("Draft changed during upload")
    if verify_assets(draft, digests):
        raise ValueError("Draft is missing assets")

    response = client.patch(path, json={"name": tag, "draft": False})
    published = response.raise_for_status().json()
    if published["draft"] or verify_assets(published, digests):
        raise ValueError("Publication could not be confirmed")
    print(published["html_url"])


if __name__ == "__main__":
    with Path("pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    with httpx2.Client(
        base_url=f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/",
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"},
        timeout=60,
    ) as client:
        publish(
            client,
            Path("dist"),
            version=Version(project["version"]),
            tag=os.environ["RELEASE_TAG"],
            commit=os.environ["RELEASE_COMMIT"],
            run_id=os.environ["GITHUB_RUN_ID"],
        )

import pytest

from scripts.validate_release import validate


def metadata(version: str) -> dict[str, str]:
    return {
        "pyproject.toml": f'[project]\nname = "ghpi"\nversion = "{version}"\n',
        "uv.lock": f'[[package]]\nname = "ghpi"\nversion = "{version}"\n',
    }


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("0.0.0", "0.1.0"),
        ("0.1.0", "0.1.1"),
        ("0.1.1", "0.2.0rc1"),
        ("0.2.0rc1", "0.2.0"),
    ],
)
def test_release_version_increases(old: str, new: str):
    validate(f"release/v{new}-42-1", metadata(old), metadata(new))


def test_accept_rerun():
    validate("release/v1.0.0-42-2", metadata("0.2.0"), metadata("1.0.0"))


@pytest.mark.parametrize("new", ["0.0.0", "0.1.0"])
def test_reject_non_increasing_version(new: str):
    with pytest.raises(ValueError, match="increase"):
        validate(f"release/v{new}-42-1", metadata("0.1.0"), metadata(new))


@pytest.mark.parametrize(
    "branch",
    [
        "release/v0.2.0-42-1",
        "release/v0x1x0-42-1",
        "release/v0.1.0",
        "release/v0.1.0-42",
        "release/v0.1.0-0-1",
        "release/v0.1.0-42-0",
        "release/v0.1.0-42-1-extra",
    ],
)
def test_reject_wrong_branch(branch: str):
    with pytest.raises(ValueError, match="branch"):
        validate(branch, metadata("0.0.0"), metadata("0.1.0"))


@pytest.mark.parametrize("path", ["pyproject.toml", "uv.lock", "README.md"])
def test_reject_unrelated_changes(path: str):
    after = metadata("0.1.0")
    after[path] = after.get(path, "") + "# unrelated\n"
    with pytest.raises(ValueError):
        validate("release/v0.1.0-42-1", metadata("0.0.0"), after)

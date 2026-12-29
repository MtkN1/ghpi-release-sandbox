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
    validate(f"release/v{new}", metadata(old), metadata(new))


@pytest.mark.parametrize("new", ["0.0.0", "0.1.0"])
def test_reject_non_increasing_version(new: str):
    with pytest.raises(ValueError, match="increase"):
        validate(f"release/v{new}", metadata("0.1.0"), metadata(new))


def test_reject_wrong_branch():
    with pytest.raises(ValueError, match="branch"):
        validate("release/v0.2.0", metadata("0.0.0"), metadata("0.1.0"))


@pytest.mark.parametrize("path", ["pyproject.toml", "uv.lock", "README.md"])
def test_reject_unrelated_changes(path: str):
    after = metadata("0.1.0")
    after[path] = after.get(path, "") + "# unrelated\n"
    with pytest.raises(ValueError):
        validate("release/v0.1.0", metadata("0.0.0"), after)

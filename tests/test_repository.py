from pathlib import Path

import pytest
from packaging.version import Version

from ghpi import Distribution, Project, SimpleRepository


def test_group_normalized_names_and_deduplicate():
    source = Distribution(
        "Some_Pkg-1.0.tar.gz", "https://example.org/Some_Pkg-1.0.tar.gz"
    )
    wheel = Distribution("some.pkg-2-py3-none-any.whl", "https://example.org/wheel")
    repo = SimpleRepository([wheel])
    repo.add(source)
    repo.extend([wheel, source])
    assert repo.projects == (Project("some-pkg", (source, wheel)),)
    assert source.version == Version("1.0")


def test_conflicting_files():
    repo = SimpleRepository(
        [Distribution("pkg-1.tar.gz", "https://a.org/pkg-1.tar.gz")]
    )
    with pytest.raises(ValueError, match="Conflicting"):
        repo.add(Distribution("pkg-1.tar.gz", "https://b.org/pkg-1.tar.gz"))


@pytest.mark.parametrize("filename", ["../bad-1.zip", "foo.whl", "foo.tar.gz"])
def test_invalid_filenames(filename: str):
    with pytest.raises(ValueError):
        Distribution(filename, "https://example.org/file")


def test_escape_attributes(tmp_path: Path):
    file = Distribution(
        "pkg-1.tar.gz",
        "https://example.org/pkg-1.tar.gz?a=1&b=2",
        requires_python=">=3.11,<4",
    )
    SimpleRepository([file]).write(tmp_path)
    page = (tmp_path / "pkg/index.html").read_text()
    assert 'href="https://example.org/pkg-1.tar.gz?a=1&amp;b=2"' in page
    assert 'data-requires-python="&gt;=3.11,&lt;4"' in page


def test_rebuild_removes_only_stale_generated_pages(tmp_path: Path):
    file = Distribution("pkg-1.tar.gz", "https://example.org/pkg-1.tar.gz")
    SimpleRepository([file]).write(tmp_path)
    assert (tmp_path / "pkg/index.html").exists()
    other = tmp_path / "other/index.html"
    other.parent.mkdir()
    other.write_text("unrelated")

    SimpleRepository().write(tmp_path)
    assert "<a " not in (tmp_path / "index.html").read_text()
    assert not (tmp_path / "pkg/index.html").exists()
    assert other.read_text() == "unrelated"


@pytest.mark.parametrize("link", ["simple", "simple/pkg"])
def test_refuse_symlinked_output(tmp_path: Path, link: str):
    target = tmp_path / "other"
    target.mkdir()
    path = tmp_path / link
    path.parent.mkdir(exist_ok=True)
    path.symlink_to(target, target_is_directory=True)
    file = Distribution("pkg-1.tar.gz", "https://example.org/pkg-1.tar.gz")
    with pytest.raises(ValueError, match="symlink"):
        SimpleRepository([file]).write(tmp_path / "simple")
    assert not (target / "index.html").exists()

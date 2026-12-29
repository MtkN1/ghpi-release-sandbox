from collections.abc import Iterable
from pathlib import Path

from pydantic.dataclasses import dataclass

from .distribution import Distribution
from .render import distribution_link, remove_stale_pages, write_page


@dataclass(frozen=True)
class Project:
    name: str
    distributions: tuple[Distribution, ...]


class SimpleRepository:
    """Group distribution files by their normalized project names."""

    def __init__(self, distributions: Iterable[Distribution] = ()) -> None:
        self._files: dict[str, dict[str, Distribution]] = {}
        self.extend(distributions)

    def add(self, distribution: Distribution) -> None:
        files = self._files.setdefault(distribution.name, {})
        existing = files.setdefault(distribution.filename, distribution)
        if existing != distribution:
            raise ValueError(f"Conflicting distributions for {distribution.filename}")

    def extend(self, distributions: Iterable[Distribution]) -> None:
        for distribution in distributions:
            self.add(distribution)

    @property
    def projects(self) -> tuple[Project, ...]:
        return tuple(
            Project(name, tuple(files[key] for key in sorted(files)))
            for name, files in sorted(self._files.items())
        )

    def write(self, output_dir: str | Path) -> None:
        """Write the root and project pages directly under output_dir."""
        root = Path(output_dir)
        if root.is_symlink():
            raise ValueError(f"Refusing to write through a symlink: {root}")
        projects = self.projects
        for project in projects:
            links = (distribution_link(d) for d in project.distributions)
            write_page(root / project.name, f"Links for {project.name}", links)

        write_page(
            root,
            "Simple index",
            (f'<a href="{p.name}/">{p.name}</a>' for p in projects),
        )
        remove_stale_pages(root, set(self._files))

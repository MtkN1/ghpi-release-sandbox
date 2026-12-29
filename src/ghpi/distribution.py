from dataclasses import field
from typing import Annotated

from packaging.utils import (
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import Version
from pydantic import Field, InstanceOf
from pydantic.dataclasses import dataclass


@dataclass(frozen=True)
class Distribution:
    """A downloadable wheel or source distribution."""

    filename: str
    url: str
    sha256: Annotated[str, Field(pattern=r"^[a-fA-F0-9]{64}$")] | None = None
    requires_python: str | None = None
    name: str = field(init=False)
    version: InstanceOf[Version] = field(init=False)

    def __post_init__(self) -> None:
        if self.filename.endswith(".whl"):
            name, version, _, _ = parse_wheel_filename(self.filename)
        else:
            name, version = parse_sdist_filename(self.filename)

        # Project names become directory names in the generated repository.
        object.__setattr__(self, "name", canonicalize_name(name, validate=True))
        object.__setattr__(self, "version", version)

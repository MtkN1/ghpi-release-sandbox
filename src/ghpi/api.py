from pathlib import Path

import httpx2

from .github import list_distributions
from .repository import SimpleRepository


def build(
    repository: str,
    *,
    output_dir: str | Path,
    token: str | None = None,
    client: httpx2.Client | None = None,
) -> None:
    """Write a Simple Repository for the published releases of owner/repo."""
    distributions = list_distributions(repository, token=token, client=client)
    SimpleRepository(distributions).write(output_dir)

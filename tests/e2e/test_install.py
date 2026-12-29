import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx2
import pytest

import ghpi

ROOT = Path(__file__).resolve().parents[2]


class LocalRelease(httpx2.BaseTransport):
    def __init__(self, assets: Path, origin: str):
        self.assets = [
            {
                "name": path.name,
                "state": "uploaded",
                "browser_download_url": f"{origin}/releases/{path.name}",
                "digest": f"sha256:{sha256(path.read_bytes()).hexdigest()}",
            }
            for path in assets.iterdir()
            if path.name.endswith((".whl", ".tar.gz"))
        ]

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/repos/MtkN1/ghpi/releases"
        return httpx2.Response(200, json=[{"draft": False, "assets": self.assets}])


@pytest.fixture(scope="module")
def index_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    site = tmp_path_factory.mktemp("site")
    assets = site / "releases"
    if dist := os.environ.get("GHPI_TEST_DIST"):
        shutil.copytree(dist, assets)
    else:
        subprocess.run(
            ["uv", "build", "--offline", "--no-cache", "--out-dir", assets],
            cwd=ROOT,
            check=True,
        )
    handler = partial(SimpleHTTPRequestHandler, directory=site)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        with httpx2.Client(transport=LocalRelease(assets, origin)) as client:
            ghpi.build("MtkN1/ghpi", output_dir=site / "ghpi/simple", client=client)

        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"{origin}/ghpi/simple/"
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize(
    "format_flag", ["--only-binary", "--no-binary"], ids=["wheel", "sdist"]
)
def test_install_ghpi(index_url: str, tmp_path: Path, format_flag: str):
    # Use only the local index and reuse dependencies from the test environment.
    env = {k: v for k, v in os.environ.items() if not k.startswith("UV_")}
    env["NO_PROXY"] = "127.0.0.1"
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "ghpi",
            f"--python={sys.executable}",
            f"--target={tmp_path}",
            f"--default-index={index_url}",
            f"{format_flag}=ghpi",
            "--no-config",
            "--no-cache",
            "--no-deps",
        ],
        env=env,
        check=True,
        timeout=60,
    )
    # Fail if Python imports the editable checkout instead of the installed package.
    result = subprocess.run(
        [sys.executable, "-c", "import ghpi; print(ghpi.__file__)"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    assert Path(result.stdout.strip()).samefile(tmp_path / "ghpi/__init__.py")

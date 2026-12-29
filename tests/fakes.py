import httpx2

from ghpi.github import Asset


class FakeGitHub(httpx2.BaseTransport):
    def __init__(self, pages: dict[str, httpx2.Response]):
        self.pages = pages
        self.requests: list[httpx2.Request] = []

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.pages[str(request.url)]


def asset(name: str, *, state: str = "uploaded", digest: str | None = None) -> Asset:
    return {
        "name": name,
        "state": state,
        "browser_download_url": f"https://github.com/owner/repo/releases/download/v1/{name}",
        "digest": digest,
    }

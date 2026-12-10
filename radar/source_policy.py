"""Source exclusions shared by collection and public views."""
from urllib.parse import urlsplit


def is_github_release_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        parts = parsed.path.strip("/").casefold().split("/")
        host = (parsed.hostname or "").rstrip(".").casefold()
    except ValueError:
        return False
    if host in {"github.com", "www.github.com"}:
        return len(parts) >= 3 and parts[2] in {"releases", "releases.atom"}
    return host == "api.github.com" and len(parts) >= 4 and parts[0] == "repos" and parts[3] == "releases"

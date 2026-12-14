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


# Exact paths of verified navigation pages incorrectly published as articles.
# Keep historical database rows and leave real children of these paths alone.
_NON_ARTICLE_PATHS = {
    "cap.csail.mit.edu": {"/events"},
    "www.amazon.science": {"/careers"},
    "research.adobe.com": {"/news"},
    "platform.claude.com": {"/docs/en/home"},
}


def is_known_non_article(url: str) -> bool:
    try:
        u = urlsplit(url)
        return u.path.rstrip("/") in _NON_ARTICLE_PATHS.get(u.hostname, ())
    except ValueError:
        return False

"""Source exclusions shared by collection and public views."""
from urllib.parse import urlsplit

NO_POST = "no_post"
NOT_POST_WORDS = frozenset("""archive archives author authors categories category cookie cookies legal
    page pages privacy tag tags terms topic topics""".split())


def is_linuxdo_url(url: str) -> bool:
    """linux.do is link-only, including links stored under another source."""
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return host == "linux.do" or host.endswith(".linux.do")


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

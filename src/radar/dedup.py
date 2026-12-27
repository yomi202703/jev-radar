"""Cross-source clustering: the same paper on arXiv, HF and a blog is one story.

Deliberately deterministic - an arXiv id, a normalized target URL, or a
normalized title. No model call, so it costs nothing and never drifts.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from . import store

ARXIV_ID = re.compile(r"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv[:\s]+)(\d{4}\.\d{4,5})", re.I)
HF_PAPER = re.compile(r"huggingface\.co/papers/(\d{4}\.\d{4,5})", re.I)
TRACKING = re.compile(r"[?&](utm_[^=]+|ref|ref_src|si|fbclid|gclid)=[^&]*", re.I)


def canonical_url(url: str) -> str:
    u = TRACKING.sub("", url or "").strip()
    u = re.sub(r"^https?://", "", u, flags=re.I)
    u = re.sub(r"^www\.", "", u, flags=re.I)
    u = re.sub(r"[?&]$", "", u).rstrip("/")
    return u.lower()


def norm_title(title: str) -> str:
    t = unicodedata.normalize("NFKC", title or "").lower()
    t = re.sub(r"\[[^\]]{1,12}\]", " ", t)      # [D], [P], [R] style flairs
    t = re.sub(r"[^\w぀-ヿ一-鿿]+", " ", t)
    return " ".join(t.split())


def _keys(row) -> list[str]:
    """Every identity this item can be matched on, strongest first.

    The paper id is read from the item's own URL only. Reading it from the body
    conflates *linking to* a paper with *being* it: a roundup post citing three
    papers would otherwise be welded to whichever id matched first, and through
    it those three unrelated papers would merge into one story.
    """
    keys = []
    for rx in (ARXIV_ID, HF_PAPER):
        m = rx.search(row["url"] or "")
        if m:
            keys.append(f"arxiv:{m.group(1)}")
            break
    keys.append(f"url:{canonical_url(row['url'])}")
    nt = norm_title(row["title"])
    if len(nt) >= 18:  # short titles collide too easily to be an identity
        keys.append(f"title:{nt}")
    return keys


def recluster() -> dict[str, int]:
    """Union-find over items; writes cluster_id back onto every row."""
    with store.connect() as conn:
        rows = list(conn.execute("SELECT id, url, title, body, source, fetched_at FROM items"))

    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    by_key: dict[str, str] = {}
    for r in rows:
        node = f"item:{r['id']}"
        find(node)
        for k in _keys(r):
            if k in by_key:
                union(node, by_key[k])
            else:
                by_key[k] = node

    groups: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        groups[find(f"item:{r['id']}")].append(r["id"])

    with store.connect() as conn:
        for members in groups.values():
            cid = sorted(members)[0]
            for item_id in members:
                conn.execute("UPDATE items SET cluster_id = ? WHERE id = ?", (cid, item_id))

    merged = sum(1 for m in groups.values() if len(m) > 1)
    return {"items": len(rows), "clusters": len(groups), "merged_clusters": merged}

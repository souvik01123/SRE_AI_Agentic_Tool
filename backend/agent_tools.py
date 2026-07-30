"""
ADO live runbook retrieval tool.
Called by main.py when the Foundry agent emits a search_ado_runbooks tool_call.
Fetches .md files directly from the SRE_RunBook ADO repo at request time
so knowledge is always up to date without any ConfigMap or pipeline checkout.
"""
import os
import re
import json
import base64
from difflib import SequenceMatcher

import httpx

# ── Config read from environment ────────────────────────────────────────────────────
_ADO_ORG     = os.environ.get("ADO_ORG",     "souvik01123")
_ADO_PROJECT = os.environ.get("ADO_PROJECT", "SRE_RunBook")
_ADO_REPO    = os.environ.get("ADO_REPO",    "SRE_RunBook")
_ADO_BRANCH  = os.environ.get("ADO_BRANCH",  "main")
_MAX_CHARS   = 12_000
# ADO_PAT read lazily so a missing secret does NOT crash pod at import time.


def _get_ado_pat() -> str:
    pat = os.environ.get("ADO_PAT", "")
    if not pat:
        raise RuntimeError("ADO_PAT env var not set. Add it to azure-agent-secret.")
    return pat


_ADO_BASE = (
    f"https://dev.azure.com/{_ADO_ORG}/{_ADO_PROJECT}"
    f"/_apis/git/repositories/{_ADO_REPO}"
)


def _auth() -> dict:
    token = base64.b64encode(f":{_get_ado_pat()}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


async def _list_md_files(client: httpx.AsyncClient) -> list[dict]:
    """Return [{path, url}] for every .md file in the repo."""
    resp = await client.get(
        f"{_ADO_BASE}/items",
        params={
            "recursionLevel": "full",
            "versionDescriptor.version": _ADO_BRANCH,
            "versionDescriptor.versionType": "branch",
            "api-version": "7.1",
        },
        headers=_auth(),
    )
    resp.raise_for_status()
    items = resp.json().get("value", [])
    return [
        {"path": it["path"], "url": it.get("url", "")}
        for it in items
        if it["path"].endswith(".md") and not it.get("isFolder", False)
    ]


async def _fetch_content(client: httpx.AsyncClient, path: str) -> str:
    """Fetch raw text content of one file from ADO."""
    resp = await client.get(
        f"{_ADO_BASE}/items",
        params={
            "path": path,
            "versionDescriptor.version": _ADO_BRANCH,
            "versionDescriptor.versionType": "branch",
            "$format": "text",
            "api-version": "7.1",
        },
        headers={**_auth(), "Accept": "text/plain"},
    )
    resp.raise_for_status()
    return resp.text


def _parse(path: str, content: str) -> dict:
    title_m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    title = (
        title_m.group(1).strip()
        if title_m
        else path.rsplit("/", 1)[-1].replace("_", " ").replace(".md", "")
    )
    parts = path.strip("/").split("/")
    category = parts[-2] if len(parts) >= 2 else "General"
    words = set(re.findall(r"\b\w{3,}\b", title.lower()))
    for h in re.findall(r"^#{1,3}\s+(.+)$", content, re.MULTILINE):
        words.update(re.findall(r"\b\w{3,}\b", h.lower()))
    return {"title": title, "category": category,
            "content": content, "path": path, "keywords": words}


def _score(rb: dict, query: str) -> float:
    q = query.lower()
    q_words = set(re.findall(r"\b\w{3,}\b", q))
    s  = len(q_words & rb["keywords"]) * 3.0
    s += SequenceMatcher(None, q, rb["title"].lower()).ratio() * 5.0
    cl = rb["content"].lower()
    for w in q_words:
        if w in cl:
            s += 0.5
    return s


async def search_ado_runbooks(query: str, top_n: int = 3) -> str:
    """
    Main tool called by the agent.
    Fetches all runbooks live from ADO, scores, returns top-N as Markdown.
    Result is prefixed with SOURCES:<json> so main.py can extract citations.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        files = await _list_md_files(client)
        runbooks = []
        for f in files:
            try:
                content = await _fetch_content(client, f["path"])
                runbooks.append(_parse(f["path"], content))
            except Exception as e:
                print(f"[agent_tools] skip {f['path']}: {e}")

    if not runbooks:
        return (
            "No runbooks could be loaded from ADO. "
            "Check ADO_PAT permissions and repo configuration."
        )

    scored = sorted(runbooks, key=lambda rb: _score(rb, query), reverse=True)
    top = [rb for rb in scored[:top_n] if _score(rb, query) > 0.5]

    if not top:
        return (
            "No runbooks matched the query. "
            "Available categories: Kubernetes, Nodes, Security. "
            "Try rephrasing with specific terms like CrashLoopBackOff, OOMKilled, NodeNotReady."
        )

    sources = [{"title": rb["title"], "category": rb["category"]} for rb in top]
    sources_line = f"SOURCES:{json.dumps(sources)}"

    parts = [sources_line]
    total = len(sources_line)
    for rb in top:
        chunk = f"### [{rb['category']}] {rb['title']}\n\n{rb['content']}"
        if total + len(chunk) > _MAX_CHARS:
            chunk = chunk[: _MAX_CHARS - total]
        parts.append(chunk)
        total += len(chunk)
        if total >= _MAX_CHARS:
            break

    return "\n\n---\n\n".join(parts)


async def list_ado_runbooks() -> list[dict]:
    """Return [{title, category, path}] for all .md files. Used by /api/runbooks."""
    async with httpx.AsyncClient(timeout=30) as client:
        files = await _list_md_files(client)
        result = []
        for f in files:
            try:
                content = await _fetch_content(client, f["path"])
                rb = _parse(f["path"], content)
                result.append({"title": rb["title"], "category": rb["category"], "path": rb["path"]})
            except Exception:
                pass
    return sorted(result, key=lambda x: (x["category"], x["title"]))

# SRE Runbook Assistant — Direct ADO edition
# Fetches runbooks live from Azure DevOps REST API. No LLM / AI Agent needed.
import os, json, asyncio, re, time, base64
from typing import AsyncGenerator
from difflib import SequenceMatcher

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# ── ADO config ────────────────────────────────────────────────────────────────
_ADO_ORG     = os.environ.get("ADO_ORG",     "souvik01123")
_ADO_PROJECT = os.environ.get("ADO_PROJECT", "SRE_RunBook")
_ADO_REPO    = os.environ.get("ADO_REPO",    "SRE_RunBook")
_ADO_BRANCH  = os.environ.get("ADO_BRANCH",  "main")
_MAX_CHARS   = 14_000   # max chars of runbook content per answer
_CACHE_TTL   = 60       # seconds to cache the full runbook list

_ADO_BASE = (
    f"https://dev.azure.com/{_ADO_ORG}/{_ADO_PROJECT}"
    f"/_apis/git/repositories/{_ADO_REPO}"
)


def _ado_pat() -> str:
    pat = os.environ.get("ADO_PAT", "")
    if not pat:
        raise RuntimeError("ADO_PAT env var not set in azure-agent-secret")
    return pat


def _auth() -> dict:
    token = base64.b64encode(f":{_ado_pat()}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


# ── In-memory runbook cache ───────────────────────────────────────────────────
_cache: list[dict] = []
_cache_ts: float = 0.0


async def _get_runbooks() -> list[dict]:
    """Fetch all .md runbooks from ADO, cache for _CACHE_TTL seconds."""
    global _cache, _cache_ts
    if _cache and (time.time() - _cache_ts) < _CACHE_TTL:
        return _cache
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(
            f"{_ADO_BASE}/items",
            params={
                "recursionLevel": "full",
                "versionDescriptor.version": _ADO_BRANCH,
                "versionDescriptor.versionType": "branch",
                "api-version": "7.1",
            },
            headers=_auth(),
        )
        r.raise_for_status()
        md_files = [
            it for it in r.json().get("value", [])
            if it["path"].endswith(".md") and not it.get("isFolder", False)
        ]
        runbooks: list[dict] = []
        for f in md_files:
            try:
                rc = await c.get(
                    f"{_ADO_BASE}/items",
                    params={
                        "path": f["path"],
                        "versionDescriptor.version": _ADO_BRANCH,
                        "versionDescriptor.versionType": "branch",
                        "$format": "text",
                        "api-version": "7.1",
                    },
                    headers={**_auth(), "Accept": "text/plain"},
                )
                rc.raise_for_status()
                runbooks.append(_parse(f["path"], rc.text))
            except Exception as e:
                print(f"[ado] skip {f['path']}: {e}")
    _cache = runbooks
    _cache_ts = time.time()
    print(f"[ado] loaded {len(runbooks)} runbooks from ADO")
    return runbooks


def _parse(path: str, content: str) -> dict:
    title_m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    title = (
        title_m.group(1).strip() if title_m
        else path.rsplit("/", 1)[-1].replace("_", " ").replace(".md", "")
    )
    parts = path.strip("/").split("/")
    category = parts[-2] if len(parts) >= 2 else "General"
    keywords = set(re.findall(r"\b\w{3,}\b", title.lower()))
    for h in re.findall(r"^#{1,3}\s+(.+)$", content, re.MULTILINE):
        keywords.update(re.findall(r"\b\w{3,}\b", h.lower()))
    return {"title": title, "category": category,
            "content": content, "path": path, "keywords": keywords}


def _score(rb: dict, query: str) -> float:
    q = query.lower()
    q_words = set(re.findall(r"\b\w{3,}\b", q))
    s  = len(q_words & rb["keywords"]) * 3.0
    s += SequenceMatcher(None, q, rb["title"].lower()).ratio() * 5.0
    for w in q_words:
        if w in rb["content"].lower():
            s += 0.5
    return s


# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(title="SRE Runbook Assistant", version="4.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── SSE stream ────────────────────────────────────────────────────────────────
async def _stream_answer(question: str) -> AsyncGenerator[str, None]:
    """
    Search ADO runbooks and stream the answer as SSE.
    Events:
      event: sources  data: [{title, category}, ...]   (emitted first)
      data: <markdown chunk with \\n -> <NL>>           (streamed text)
      data: [DONE]
    """
    try:
        runbooks = await _get_runbooks()
    except Exception as e:
        yield f"data: \u26a0\ufe0f Could not load runbooks from ADO: {e}\n\n"
        yield "data: [DONE]\n\n"
        return

    if not runbooks:
        yield "data: No runbooks found in the ADO repository.\n\n"
        yield "data: [DONE]\n\n"
        return

    scored = sorted(runbooks, key=lambda rb: _score(rb, question), reverse=True)
    top = [rb for rb in scored[:3] if _score(rb, question) > 0.3]

    if not top:
        cats = sorted({rb["category"] for rb in runbooks})
        titles = ", ".join(rb["title"] for rb in scored[:5])
        msg = (
            f"No runbook closely matched **\"{question}\"**.\n\n"
            f"**Available categories:** {', '.join(cats)}\n\n"
            f"**Closest topics:** {titles}\n\n"
            f"Try rephrasing with specific terms like *CrashLoopBackOff*, "
            f"*OOMKilled*, *NodeNotReady*, *ImagePullBackOff*."
        )
        for piece in [msg[i:i+200] for i in range(0, len(msg), 200)]:
            yield f"data: {piece.replace(chr(10), '<NL>')}\n\n"
            await asyncio.sleep(0.01)
        yield "data: [DONE]\n\n"
        return

    # Emit sources
    sources = [{"title": rb["title"], "category": rb["category"]} for rb in top]
    yield f"event: sources\ndata: {json.dumps(sources)}\n\n"

    # Build and stream answer
    answer = "\n\n---\n\n".join(
        f"## [{rb['category']}] {rb['title']}\n\n{rb['content']}" for rb in top
    )
    if len(answer) > _MAX_CHARS:
        answer = answer[:_MAX_CHARS] + "\n\n*[truncated — see ADO for full runbook]*"

    for i in range(0, len(answer), 200):
        piece = answer[i:i+200].replace("\n", "<NL>")
        yield f"data: {piece}\n\n"
        await asyncio.sleep(0.01)

    yield "data: [DONE]\n\n"


# ── Models ────────────────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    question: str

class AskResponse(BaseModel):
    answer: str
    sources: list[dict] = []


# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/healthz")
async def health():
    return {
        "status": "ok",
        "version": "4.0.0",
        "ado_repo": f"{_ADO_ORG}/{_ADO_PROJECT}/{_ADO_REPO}@{_ADO_BRANCH}",
        "runbooks_cached": len(_cache),
    }


@app.get("/api/runbooks")
async def list_runbooks():
    """List all runbooks available in ADO."""
    try:
        rbs = await _get_runbooks()
        return sorted(
            [{"title": rb["title"], "category": rb["category"], "path": rb["path"]} for rb in rbs],
            key=lambda x: (x["category"], x["title"]),
        )
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/ask/stream")
async def ask_stream(q: str):
    """SSE streaming endpoint — searches ADO and streams matching runbooks."""
    question = q.strip()
    if not question:
        async def _empty():
            yield "data: Please ask a question.\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(_empty(), media_type="text/event-stream")
    return StreamingResponse(
        _stream_answer(question),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    """Non-streaming fallback."""
    try:
        runbooks = await _get_runbooks()
        scored = sorted(runbooks, key=lambda rb: _score(rb, req.question), reverse=True)
        top = [rb for rb in scored[:2] if _score(rb, req.question) > 0.3]
        if not top:
            return AskResponse(answer="No matching runbook found.", sources=[])
        sources = [{"title": rb["title"], "category": rb["category"]} for rb in top]
        answer = "\n\n---\n\n".join(
            f"## [{rb['category']}] {rb['title']}\n\n{rb['content']}" for rb in top
        )
        return AskResponse(answer=answer[:_MAX_CHARS], sources=sources)
    except Exception as e:
        return AskResponse(answer=f"Error: {e}", sources=[])



# ── FastAPI app ────────────────────────────────────────────────────────────────────
app = FastAPI(title="SRE Runbook Agent", version="3.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helpers ──────────────────────────────────────────────────────────────────────────
def _extract_sources(tool_output: str) -> tuple[list[dict], str]:
    """
    agent_tools.search_ado_runbooks() prefixes results with SOURCES:<json>.
    Extract and remove that line, return (sources_list, clean_context).
    """
    lines = tool_output.split("\n", 1)
    if lines[0].startswith("SOURCES:"):
        try:
            sources = json.loads(lines[0][len("SOURCES:"):])
            return sources, lines[1] if len(lines) > 1 else ""
        except json.JSONDecodeError:
            pass
    return [], tool_output


async def _run_agent_stream(
    thread_id: str,
    question: str,
) -> AsyncGenerator[str, None]:
    """
    Post a user message to the thread, start a streaming run.
    Yield SSE events:
      - event: thread_id  data: <id>          (first event, browser persists this)
      - event: sources    data: <json>        (when tool returns sources)
      - data: <token>                         (text delta, newlines as <NL>)
      - data: [DONE]                          (stream end)
    """
    client = _get_client()

    # Post user message — flat on AgentsClient in azure-ai-agents 1.x
    client.messages.create(
        thread_id=thread_id,
        role="user",
        content=question,
    )

    # Emit the thread ID first so the browser can store it for the next question
    yield f"event: thread_id\ndata: {thread_id}\n\n"

    # Start streaming run — flat on AgentsClient in azure-ai-agents 1.x
    with client.runs.stream(
        thread_id=thread_id,
        agent_id=_AGENT_ID,
    ) as stream:
        for event_type, event_data, _ in stream:

            # Text delta - MessageDeltaChunk carries the incremental tokens
            if isinstance(event_data, MessageDeltaChunk):
                for block in (getattr(event_data.delta, 'content', None) or []):
                    if hasattr(block, 'text') and getattr(block.text, 'value', None):
                        chunk = block.text.value.replace("\n", "<NL>")
                        yield f"data: {chunk}\n\n"

            # Tool call - requires_action on the ThreadRun
            elif isinstance(event_data, ThreadRun) and event_data.status == RunStatus.REQUIRES_ACTION:
                action = event_data.required_action
                if isinstance(action, SubmitToolOutputsAction):
                    tool_outputs = []
                    all_sources: list[dict] = []

                    for tc in action.submit_tool_outputs.tool_calls:
                        if isinstance(tc, RequiredFunctionToolCall):
                            if tc.function.name == "search_ado_runbooks":
                                args = json.loads(tc.function.arguments or "{}")
                                query = args.get("query", question)
                                print(f"[agent] tool_call search_ado_runbooks query={query!r}")
                                result = await search_ado_runbooks(query)
                                sources, clean = _extract_sources(result)
                                all_sources.extend(sources)
                                tool_outputs.append({"tool_call_id": tc.id, "output": clean})
                            else:
                                tool_outputs.append({"tool_call_id": tc.id, "output": "Tool not found."})

                    if all_sources:
                        yield f"event: sources\ndata: {json.dumps(all_sources)}\n\n"

                    # New sub-client API: stream.submit_tool_outputs()
                    stream.submit_tool_outputs(tool_outputs=tool_outputs)

    yield "data: [DONE]\n\n"


# ── API models ────────────────────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    question: str
    thread_id: str | None = None

class AskResponse(BaseModel):
    answer: str
    thread_id: str
    sources: list[dict] = []


# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/healthz")
async def health():
    """Always returns 200 — pod stays Running even if agent creds not yet ready."""
    return {
        "status": "ok",
        "agent_id": _AGENT_ID or "NOT SET",
        "model": _DEPLOYMENT,
        "endpoint": (_ENDPOINT[:40] + "...") if _ENDPOINT else "NOT SET",
    }


@app.get("/api/runbooks")
async def list_runbooks():
    """Live listing from ADO repo."""
    try:
        return await list_ado_runbooks()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/ask/stream")
async def ask_stream(q: str, thread_id: str | None = None):
    """
    SSE streaming endpoint.
    Pass ?thread_id=<id> to continue a conversation; omit to start a new thread.
    First SSE event is 'event: thread_id' so the browser can persist it.
    """
    question = q.strip()
    if not question:
        async def _empty():
            yield "data: Please ask a question.\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(_empty(), media_type="text/event-stream")

    if not thread_id:
        # New sub-client API: client.threads.create()
        thread = _get_client().threads.create()
        thread_id = thread.id

    return StreamingResponse(
        _run_agent_stream(thread_id, question),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    """Non-streaming fallback - uses create_and_process run."""
    client = _get_client()
    thread_id = req.thread_id
    if not thread_id:
        thread = client.threads.create()
        thread_id = thread.id

    client.messages.create(
        thread_id=thread_id,
        role="user",
        content=req.question,
    )
    client.runs.create_and_process(
        thread_id=thread_id,
        agent_id=_AGENT_ID,
    )

    messages = client.messages.list(thread_id=thread_id)
    answer = ""
    for msg in messages.data:
        if msg.role == "assistant":
            for block in msg.content:
                if hasattr(block, "text"):
                    answer = block.text.value
                    break
            break

    return AskResponse(answer=answer, thread_id=thread_id, sources=[])


@app.delete("/api/thread/{thread_id}")
async def delete_thread(thread_id: str):
    """Browser calls this on tab/window close to clean up thread."""
    try:
        _get_client().threads.delete(thread_id)
    except Exception:
        pass
    return {"deleted": thread_id}


"""
SRE Runbook Chatbot Backend — Azure AI Foundry Agent edition

Flow per request:
  1. Frontend opens EventSource to GET /api/ask/stream?q=...&thread_id=<id>
  2. Backend creates a new thread (or reuses existing) in AI Foundry
  3. Posts user message to the thread
  4. Starts a streaming run on the agent
  5. When agent emits tool_call for search_ado_runbooks:
       - Backend calls agent_tools.search_ado_runbooks(query)
       - Submits tool output back to the run
  6. Streams text_delta events to frontend as SSE
  7. Returns thread_id in first SSE event so browser can persist it
"""
import os, json, asyncio, re
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (
    RequiredFunctionToolCall,
    SubmitToolOutputsAction,
    MessageDeltaChunk,
    ThreadRun,
)
from azure.core.credentials import AzureKeyCredential

from agent_tools import search_ado_runbooks, list_ado_runbooks

# ── Config ────────────────────────────────────────────────────────────────────
_ENDPOINT   = os.environ["AI_PROJECT_ENDPOINT"]
_API_KEY    = os.environ["AZURE_OPENAI_API_KEY"]
_AGENT_ID   = os.environ["AZURE_AGENT_ID"]
_DEPLOYMENT = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "sre-assistant")

# ── AI Foundry client (one shared instance) ───────────────────────────────────
_project_client = AIProjectClient(
    endpoint=_ENDPOINT,
    credential=AzureKeyCredential(_API_KEY),
)

# ── FastAPI app ───────────────────────────────────────────────────────────────
app = FastAPI(title="SRE Runbook Agent", version="3.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helpers ───────────────────────────────────────────────────────────────────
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
    agents = _project_client.agents

    # Post the user message
    agents.create_message(thread_id=thread_id, role="user", content=question)

    # Emit the thread ID first so the browser can store it for the next question
    yield f"event: thread_id\ndata: {thread_id}\n\n"

    # Start streaming run
    with agents.create_stream(thread_id=thread_id, agent_id=_AGENT_ID) as stream:
        for event_type, event_data, _ in stream:

            # Text delta ─────────────────────────────────────────────────────
            if isinstance(event_data, MessageDeltaChunk):
                for block in (event_data.delta.content or []):
                    text = getattr(block, "text", None)
                    if text and getattr(text, "value", None):
                        chunk = text.value.replace("\n", "<NL>")
                        yield f"data: {chunk}\n\n"

            # Tool call ──────────────────────────────────────────────────────
            elif isinstance(event_data, ThreadRun) and event_data.status == "requires_action":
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

                    agents.submit_tool_outputs_to_stream(
                        stream=stream,
                        thread_id=thread_id,
                        run_id=event_data.id,
                        tool_outputs=tool_outputs,
                    )

    yield "data: [DONE]\n\n"


# ── API models ────────────────────────────────────────────────────────────────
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
    return {"status": "ok", "agent_id": _AGENT_ID, "model": _DEPLOYMENT}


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
        thread = _project_client.agents.create_thread()
        thread_id = thread.id

    return StreamingResponse(
        _run_agent_stream(thread_id, question),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    """Non-streaming fallback."""
    agents = _project_client.agents
    thread_id = req.thread_id
    if not thread_id:
        thread = agents.create_thread()
        thread_id = thread.id

    agents.create_message(thread_id=thread_id, role="user", content=req.question)
    agents.create_and_process_run(thread_id=thread_id, agent_id=_AGENT_ID)

    messages = agents.list_messages(thread_id=thread_id)
    answer = ""
    for msg in messages.value:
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
        _project_client.agents.delete_thread(thread_id)
    except Exception:
        pass
    return {"deleted": thread_id}

import os
import re
from pathlib import Path
from difflib import SequenceMatcher
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from openai import AsyncAzureOpenAI

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(title="SRE Runbook Assistant", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Azure OpenAI client ───────────────────────────────────────────────────────
_ENDPOINT   = os.environ["AZURE_OPENAI_ENDPOINT"]          # required
_API_KEY    = os.environ["AZURE_OPENAI_API_KEY"]           # required
_DEPLOYMENT = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "sre-assistant")
_API_VER    = os.environ.get("AZURE_OPENAI_API_VERSION", "2025-01-01-preview")

aoai = AsyncAzureOpenAI(
    azure_endpoint=_ENDPOINT,
    api_key=_API_KEY,
    api_version=_API_VER,
)

# ── Runbook loader ────────────────────────────────────────────────────────────
RUNBOOK_DIR = Path(os.getenv("RUNBOOK_DIR", "/runbooks"))

def load_runbooks() -> dict[str, dict]:
    """Load all .md files → {title: {content, path, category, keywords}}."""
    runbooks = {}
    for md_path in RUNBOOK_DIR.rglob("*.md"):
        try:
            text = md_path.read_text(encoding="utf-8")
            title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
            title = title_match.group(1).strip() if title_match else md_path.stem.replace("_", " ")
            category = md_path.parent.name
            words = set(re.findall(r"\b\w{3,}\b", title.lower()))
            headings = re.findall(r"^#{1,3}\s+(.+)$", text, re.MULTILINE)
            for h in headings:
                words.update(re.findall(r"\b\w{3,}\b", h.lower()))
            runbooks[title] = {
                "title": title,
                "content": text,
                "path": str(md_path),
                "category": category,
                "keywords": words,
            }
        except Exception:
            pass
    return runbooks

RUNBOOKS: dict[str, dict] = {}

@app.on_event("startup")
async def startup():
    global RUNBOOKS
    RUNBOOKS = load_runbooks()
    print(f"[SRE Bot] Loaded {len(RUNBOOKS)} runbooks | deployment={_DEPLOYMENT}")

# ── Search ────────────────────────────────────────────────────────────────────
def score_runbook(runbook: dict, query: str) -> float:
    q = query.lower()
    q_words = set(re.findall(r"\b\w{3,}\b", q))
    score = 0.0
    overlap = q_words & runbook["keywords"]
    score += len(overlap) * 3.0
    title_sim = SequenceMatcher(None, q, runbook["title"].lower()).ratio()
    score += title_sim * 5.0
    content_lower = runbook["content"].lower()
    for word in q_words:
        if word in content_lower:
            score += 0.5
    return score

def find_best_runbooks(query: str, top_n: int = 3) -> list[dict]:
    scored = [(rb, score_runbook(rb, query)) for rb in RUNBOOKS.values()]
    scored.sort(key=lambda x: x[1], reverse=True)
    return [rb for rb, s in scored[:top_n] if s > 0.5]

# ── Context assembly ──────────────────────────────────────────────────────────
_MAX_CONTEXT_CHARS = 12_000   # ~3 k tokens — leave room for system + answer

def build_context(runbooks: list[dict]) -> str:
    """Concatenate runbook markdown up to _MAX_CONTEXT_CHARS."""
    parts: list[str] = []
    total = 0
    for rb in runbooks:
        chunk = f"### [{rb['category']}] {rb['title']}\n\n{rb['content']}"
        if total + len(chunk) > _MAX_CONTEXT_CHARS:
            chunk = chunk[: _MAX_CONTEXT_CHARS - total]
        parts.append(chunk)
        total += len(chunk)
        if total >= _MAX_CONTEXT_CHARS:
            break
    return "\n\n---\n\n".join(parts)

_SYSTEM_PROMPT = """\
You are an expert SRE assistant for Kubernetes and AKS.
Answer the user's question using ONLY the runbook context provided.
Be concise, precise, and include specific kubectl commands where relevant.
Format your answer in Markdown (headings, code blocks, bullet lists).
If the context does not cover the question, say so clearly.
"""

# ── OpenAI streaming helper ───────────────────────────────────────────────────
async def stream_answer(question: str, runbooks: list[dict]) -> AsyncGenerator[str, None]:
    """Yield SSE-formatted chunks from Azure OpenAI."""
    if not runbooks:
        no_match = (
            "I couldn't find a specific runbook matching your question.\n\n"
            "Available topics: "
            + ", ".join(sorted({rb['category'] for rb in RUNBOOKS.values()}))
            + ".\n\nTry asking about: CrashLoopBackOff, OOMKilled, Node NotReady, "
              "High CPU Usage, Certificate Expired, etc."
        )
        yield f"data: {no_match}\n\n"
        yield "data: [DONE]\n\n"
        return

    context = build_context(runbooks)
    sources_json = str([{"title": rb["title"], "category": rb["category"]} for rb in runbooks])
    # First event: sources metadata
    yield f"event: sources\ndata: {sources_json}\n\n"

    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user",   "content": f"Context:\n{context}\n\nQuestion: {question}"},
    ]
    async with aoai.chat.completions.stream(
        model=_DEPLOYMENT,
        messages=messages,
        max_tokens=1024,
        temperature=0.2,
    ) as stream:
        async for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                # Escape newlines so each SSE data line is valid
                yield f"data: {delta.replace(chr(10), '<NL>')}\n\n"
    yield "data: [DONE]\n\n"

# ── API models ────────────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    question: str

class AskResponse(BaseModel):
    answer: str
    matched_runbooks: list[str] = []
    sources: list[dict] = []

# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/healthz")
async def health():
    return {"status": "ok", "runbooks_loaded": len(RUNBOOKS), "model": _DEPLOYMENT}

@app.get("/api/runbooks")
async def list_runbooks():
    return [
        {"title": rb["title"], "category": rb["category"]}
        for rb in sorted(RUNBOOKS.values(), key=lambda x: (x["category"], x["title"]))
    ]

@app.get("/api/ask/stream")
async def ask_stream(q: str):
    """SSE endpoint — yields sources event then token-by-token answer."""
    question = q.strip()
    if not question:
        async def _empty():
            yield "data: Please ask a question.\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(_empty(), media_type="text/event-stream")

    matches = find_best_runbooks(question, top_n=3)
    return StreamingResponse(
        stream_answer(question, matches),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@app.post("/api/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    """Non-streaming fallback — collects full response then returns JSON."""
    query = req.question.strip()
    if not query:
        return AskResponse(answer="Please ask a question about your Kubernetes or AKS infrastructure.")

    matches = find_best_runbooks(query, top_n=3)
    if not matches:
        return AskResponse(answer="No matching runbooks found.", matched_runbooks=[])

    context = build_context(matches)
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user",   "content": f"Context:\n{context}\n\nQuestion: {query}"},
    ]
    resp = await aoai.chat.completions.create(
        model=_DEPLOYMENT,
        messages=messages,
        max_tokens=1024,
        temperature=0.2,
    )
    answer = resp.choices[0].message.content or ""
    sources = [{"title": rb["title"], "category": rb["category"]} for rb in matches]
    return AskResponse(
        answer=answer,
        matched_runbooks=[rb["title"] for rb in matches],
        sources=sources,
    )

import os
import re
import glob
from pathlib import Path
from difflib import SequenceMatcher

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(title="SRE Runbook Assistant", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Runbook loader ────────────────────────────────────────────────────────────
RUNBOOK_DIR = Path(os.getenv("RUNBOOK_DIR", "/runbooks"))

def load_runbooks() -> dict[str, dict]:
    """Load all .md files into memory as {title: {content, path, category, keywords}}."""
    runbooks = {}
    for md_path in RUNBOOK_DIR.rglob("*.md"):
        try:
            text = md_path.read_text(encoding="utf-8")
            # Extract title from first # heading
            title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
            title = title_match.group(1).strip() if title_match else md_path.stem.replace("_", " ")
            # Category from parent folder name
            category = md_path.parent.name
            # Keywords: title words + all heading words + code block commands
            words = set(re.findall(r"\b\w{3,}\b", title.lower()))
            headings = re.findall(r"^#{1,3}\s+(.+)$", text, re.MULTILINE)
            for h in headings:
                words.update(re.findall(r"\b\w{3,}\b", h.lower()))
            code_cmds = re.findall(r"`([^`]+)`|```[\w]*\n(.*?)```", text, re.DOTALL)
            runbooks[title] = {
                "title": title,
                "content": text,
                "path": str(md_path),
                "category": category,
                "keywords": words,
            }
        except Exception:
            pass
    return runbooks

RUNBOOKS: dict[str, dict] = {}

@app.on_event("startup")
async def startup():
    global RUNBOOKS
    RUNBOOKS = load_runbooks()
    print(f"[SRE Bot] Loaded {len(RUNBOOKS)} runbooks from {RUNBOOK_DIR}")

# ── Search ────────────────────────────────────────────────────────────────────
def score_runbook(runbook: dict, query: str) -> float:
    q = query.lower()
    q_words = set(re.findall(r"\b\w{3,}\b", q))
    score = 0.0
    # Keyword overlap
    overlap = q_words & runbook["keywords"]
    score += len(overlap) * 3.0
    # Title similarity
    title_sim = SequenceMatcher(None, q, runbook["title"].lower()).ratio()
    score += title_sim * 5.0
    # Full-text word presence
    content_lower = runbook["content"].lower()
    for word in q_words:
        if word in content_lower:
            score += 0.5
    return score

def find_best_runbooks(query: str, top_n: int = 3) -> list[dict]:
    scored = [(rb, score_runbook(rb, query)) for rb in RUNBOOKS.values()]
    scored.sort(key=lambda x: x[1], reverse=True)
    return [rb for rb, s in scored[:top_n] if s > 0.5]

# ── Answer builder ────────────────────────────────────────────────────────────
def extract_section(content: str, section: str) -> str:
    pattern = rf"##\s+{section}\s*\n(.*?)(?=\n##|\Z)"
    m = re.search(pattern, content, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else ""

def build_answer(query: str, runbooks: list[dict]) -> str:
    if not runbooks:
        return (
            "I couldn't find a specific runbook matching your question.\n\n"
            "Available runbook categories:\n"
            + "\n".join(f"- **{cat}**: {', '.join(rb['title'] for rb in RUNBOOKS.values() if rb['category'] == cat)}"
                        for cat in sorted({rb['category'] for rb in RUNBOOKS.values()}))
            + "\n\nTry asking about: CrashLoopBackOff, OOMKilled, Node NotReady, High CPU Usage, Certificate Expired, etc."
        )

    primary = runbooks[0]
    answer_parts = []

    # Header
    answer_parts.append(f"## {primary['title']}\n*Category: {primary['category']}*\n")

    # Overview
    overview = extract_section(primary["content"], "Overview")
    if overview:
        answer_parts.append(f"### Overview\n{overview}\n")

    # Symptoms
    symptoms = extract_section(primary["content"], "Symptoms")
    if symptoms:
        answer_parts.append(f"### Symptoms\n{symptoms}\n")

    # Investigation
    investigation = extract_section(primary["content"], "Investigation")
    if investigation:
        answer_parts.append(f"### Investigation Steps\n{investigation}\n")

    # Recovery
    recovery = extract_section(primary["content"], "Recovery")
    if recovery:
        answer_parts.append(f"### Recovery\n{recovery}\n")

    # Related runbooks (if more matches)
    if len(runbooks) > 1:
        related = ", ".join(f"**{rb['title']}**" for rb in runbooks[1:])
        answer_parts.append(f"\n---\n*Related runbooks: {related}*")

    return "\n".join(answer_parts)

# ── API models ────────────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    question: str

class AskResponse(BaseModel):
    answer: str
    matched_runbooks: list[str] = []

# ── Routes ────────────────────────────────────────────────────────────────────
@app.get("/healthz")
async def health():
    return {"status": "ok", "runbooks_loaded": len(RUNBOOKS)}

@app.get("/api/runbooks")
async def list_runbooks():
    return [
        {"title": rb["title"], "category": rb["category"]}
        for rb in sorted(RUNBOOKS.values(), key=lambda x: (x["category"], x["title"]))
    ]

@app.post("/api/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    query = req.question.strip()
    if not query:
        return AskResponse(answer="Please ask a question about your Kubernetes or AKS infrastructure.")

    matches = find_best_runbooks(query, top_n=3)
    answer = build_answer(query, matches)
    return AskResponse(
        answer=answer,
        matched_runbooks=[rb["title"] for rb in matches],
    )

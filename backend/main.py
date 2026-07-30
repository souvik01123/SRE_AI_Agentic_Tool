# SRE Runbook Chatbot Backend — Azure AI Agents edition
# Uses AgentsClient directly against the AIServices endpoint.
# No AI Foundry Hub/Project needed.
import os, json, asyncio, re
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from azure.ai.agents import AgentsClient
from azure.ai.agents.models import (
    RequiredFunctionToolCall,
    SubmitToolOutputsAction,
    MessageDeltaChunk,
    ThreadRun,
    RunStatus,
)
from azure.identity import DefaultAzureCredential

from agent_tools import search_ado_runbooks, list_ado_runbooks

# Config — use .get() so missing vars don't crash import; /healthz reports state
_ENDPOINT   = os.environ.get("AI_PROJECT_ENDPOINT", "")
_AGENT_ID   = os.environ.get("AZURE_AGENT_ID", "")
_DEPLOYMENT = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "sre-assistant")

# AgentsClient initialised lazily on first real request so /healthz always
# returns 200 even before DefaultAzureCredential can reach the IMDS endpoint.
_agents_client: AgentsClient | None = None


def _get_client() -> AgentsClient:
    global _agents_client
    if _agents_client is None:
        if not _ENDPOINT:
            raise RuntimeError("AI_PROJECT_ENDPOINT env var not set")
        _agents_client = AgentsClient(
            endpoint=_ENDPOINT,
            credential=DefaultAzureCredential(),
        )
    return _agents_client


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

    client.threads.messages.create(
        thread_id=thread_id,
        role="user",
        content=req.question,
    )
    client.threads.runs.create_and_process(
        thread_id=thread_id,
        agent_id=_AGENT_ID,
    )

    messages = client.threads.messages.list(thread_id=thread_id)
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


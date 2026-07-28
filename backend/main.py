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



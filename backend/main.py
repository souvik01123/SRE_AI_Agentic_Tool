"""
SRE Runbook Chatbot Backend
Reads all .md runbooks at startup, answers questions via keyword search + context assembly.
"""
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

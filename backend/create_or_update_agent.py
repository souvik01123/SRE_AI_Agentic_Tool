#!/usr/bin/env python3
# create_or_update_agent.py
# Creates or updates the RunBookSearch agent using azure-ai-agents AgentsClient.
# Connects to ADO SRE_RunBook repo via search_ado_runbooks function tool.
# Auth: AzureCliCredential (az login done by pipeline) -> DefaultAzureCredential fallback.
import os
import sys

from azure.ai.agents import AgentsClient
from azure.identity import AzureCliCredential, DefaultAzureCredential

ENDPOINT   = os.environ["AI_PROJECT_ENDPOINT"]
AGENT_NAME = "RunBookSearch"
MODEL      = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "sre-assistant")

# ADO repo details baked into system prompt so the agent knows its knowledge source
ADO_ORG     = os.environ.get("ADO_ORG",     "souvik01123")
ADO_PROJECT = os.environ.get("ADO_PROJECT", "SRE_RunBook")
ADO_REPO    = os.environ.get("ADO_REPO",    "SRE_RunBook")
ADO_BRANCH  = os.environ.get("ADO_BRANCH",  "main")

SYSTEM_PROMPT = f"""\
You are RunBookSearch, an expert SRE assistant specialising in Kubernetes and AKS.

You have access to a live runbook knowledge base stored in Azure DevOps:
  Org:     {ADO_ORG}
  Project: {ADO_PROJECT}
  Repo:    {ADO_REPO}
  Branch:  {ADO_BRANCH}
  URL:     https://dev.azure.com/{ADO_ORG}/_git/{ADO_REPO}

The runbook categories are:
  - Kubernetes/  : CrashLoopBackOff, ImagePullBackOff, OOMKilled, Pending Pod,
                   Evicted Pod, Terminating Pod, DNS Resolution Failure,
                   Deployment Rollout Failed, PVC Pending, Ingress Not Working,
                   Container Creating, Service Not Reachable
  - Nodes/       : Node NotReady, High CPU Usage, High Memory Usage
  - Security/    : Certificate Expired

For EVERY question you MUST:
1. Call search_ado_runbooks with a concise query term (e.g. 'CrashLoopBackOff', 'OOMKilled', 'NodeNotReady').
2. Answer ONLY using the returned runbook content — never from general knowledge.
3. Format your answer in Markdown with clear headings, numbered steps, and fenced bash code blocks.
4. If no matching runbook is found, say so clearly and suggest the closest available topic.
5. End with a '## Sources' section citing the runbook title and category.
"""

FUNCTION_DEF = {
    "name": "search_ado_runbooks",
    "description": (
        "Search the SRE runbook knowledge base stored in Azure DevOps repo "
        f"https://dev.azure.com/{ADO_ORG}/_git/{ADO_REPO}. "
        "Fetches the most relevant runbook sections as Markdown text. "
        "ALWAYS call this before answering any Kubernetes, AKS, or infrastructure question."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "Concise search query matching a runbook topic, e.g.: "
                    "'CrashLoopBackOff', 'OOMKilled', 'NodeNotReady', "
                    "'ImagePullBackOff', 'PVC Pending', 'Certificate Expired'"
                )
            }
        },
        "required": ["query"]
    }
}


def get_credential():
    """AzureCliCredential in pipeline; DefaultAzureCredential elsewhere."""
    try:
        cred = AzureCliCredential()
        cred.get_token("https://cognitiveservices.azure.com/.default")
        return cred
    except Exception:
        return DefaultAzureCredential()


def main():
    client = AgentsClient(endpoint=ENDPOINT, credential=get_credential())

    # Delete any existing agent with same name (idempotent recreate)
    try:
        for ag in client.list_agents():
            if ag.name == AGENT_NAME:
                print(f"[agent-setup] Deleting existing {ag.id} ({ag.name})", file=sys.stderr)
                client.delete_agent(ag.id)
    except Exception as exc:
        print(f"[agent-setup] Warning: could not list/delete agents: {exc}", file=sys.stderr)

    # Create fresh RunBookSearch agent with ADO function tool
    agent = client.create_agent(
        model=MODEL,
        name=AGENT_NAME,
        instructions=SYSTEM_PROMPT,
        tools=[{"type": "function", "function": FUNCTION_DEF}],
    )
    print(f"[agent-setup] Created: name={agent.name} id={agent.id}", file=sys.stderr)
    print(agent.id)  # stdout only -- captured by pipeline via AGENT_ID=$(...)


if __name__ == "__main__":
    main()

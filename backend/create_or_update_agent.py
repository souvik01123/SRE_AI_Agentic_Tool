#!/usr/bin/env python3
# create_or_update_agent.py
# Creates or recreates sre-runbook-agent using azure-ai-agents AgentsClient.
# AIServices endpoint (https://<account>.cognitiveservices.azure.com/) - no Foundry Hub needed.
# Auth: AzureCliCredential (az login done by pipeline) -> DefaultAzureCredential fallback.
import os
import sys

from azure.ai.agents import AgentsClient
from azure.ai.agents.models import FunctionTool, FunctionDefinition, ToolDefinition
from azure.identity import AzureCliCredential, DefaultAzureCredential

ENDPOINT   = os.environ["AI_PROJECT_ENDPOINT"]
AGENT_NAME = "sre-runbook-agent"
MODEL      = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "sre-assistant")

SYSTEM_PROMPT = (
    "You are an expert SRE assistant specialising in Kubernetes and AKS.\n\n"
    "You have access to search_ado_runbooks which fetches live runbooks from Azure DevOps.\n\n"
    "For every question you MUST:\n"
    "1. Call search_ado_runbooks with a concise query.\n"
    "2. Answer using ONLY the returned runbook content.\n"
    "3. Format in Markdown with headings, bullets, and fenced code blocks.\n"
    "4. If no matching runbook exists, say so clearly.\n"
    "5. Cite runbook titles under a Sources heading."
)

FUNCTION_DEF = {
    "name": "search_ado_runbooks",
    "description": (
        "Search the SRE runbook knowledge base in Azure DevOps. "
        "Returns the most relevant runbook sections as Markdown text. "
        "Always call this before answering any Kubernetes or AKS question."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Concise search query, e.g. 'CrashLoopBackOff fix'"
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

    # Delete any existing agent with same name (idempotent)
    try:
        for ag in client.list_agents():
            if ag.name == AGENT_NAME:
                print(f"[agent-setup] Deleting {ag.id} ({ag.name})", file=sys.stderr)
                client.delete_agent(ag.id)
    except Exception as exc:
        print(f"[agent-setup] Warning: could not list/delete agents: {exc}", file=sys.stderr)

    # Create fresh agent
    agent = client.create_agent(
        model=MODEL,
        name=AGENT_NAME,
        instructions=SYSTEM_PROMPT,
        tools=[{"type": "function", "function": FUNCTION_DEF}],
    )
    print(f"[agent-setup] Created: name={agent.name} id={agent.id}", file=sys.stderr)
    print(agent.id)  # stdout only -- captured by pipeline via $()


if __name__ == "__main__":
    main()

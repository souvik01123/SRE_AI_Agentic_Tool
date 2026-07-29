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
# Endpoint must be: https://<account>.services.ai.azure.com/api/projects/<project>
# e.g. https://sbiswas103.services.ai.azure.com/api/projects/ai103_first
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


ENDPOINT   = os.environ["AI_PROJECT_ENDPOINT"]
AGENT_NAME = "sre-runbook-agent"
MODEL      = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "sre-assistant")

SYSTEM_PROMPT = """You are an expert SRE (Site Reliability Engineer) assistant specialising in Kubernetes and Azure Kubernetes Service (AKS).

You have access to a tool called search_ado_runbooks which retrieves relevant runbook documents from the SRE knowledge base stored in Azure DevOps.

For every user question you MUST:
1. Call search_ado_runbooks with a concise search query derived from the user question.
2. Use ONLY the returned runbook content to form your answer - do not use prior knowledge.
3. Answer in clear, structured Markdown using headings, bullet lists, and fenced code blocks for kubectl commands.
4. If the runbooks do not cover the topic, say so explicitly and suggest what to search for.
5. Always cite the runbook titles you used at the end of your answer under a Sources heading."""

FUNCTION_TOOL = {
    "type": "function",
    "function": {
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
                    "description": "A concise search query, e.g. 'CrashLoopBackOff fix' or 'node not ready troubleshoot'"
                }
            },
            "required": ["query"]
        }
    }
}


def get_credential():
    """Use AzureCliCredential in pipeline (az login already done), else DefaultAzureCredential."""
    try:
        cred = AzureCliCredential()
        # Quick smoke-test: if this raises, fall back
        cred.get_token("https://cognitiveservices.azure.com/.default")
        return cred
    except Exception:
        return DefaultAzureCredential()


def main():
    credential = get_credential()
    client = AIProjectClient(
        endpoint=ENDPOINT,
        credential=credential,
    )

    # Delete any existing agent with same name (idempotent)
    try:
        response = client.agents.list_agents()
        agents_list = getattr(response, 'data', None) or getattr(response, 'value', [])
        for ag in agents_list:
            if ag.name == AGENT_NAME:
                print(f"[agent-setup] Deleting existing agent {ag.id} ({ag.name})", file=sys.stderr)
                client.agents.delete_agent(ag.id)
    except Exception as e:
        print(f"[agent-setup] Warning: could not list/delete existing agents: {e}", file=sys.stderr)

    # Create fresh agent
    agent = client.agents.create_agent(
        model=MODEL,
        name=AGENT_NAME,
        instructions=SYSTEM_PROMPT,
        tools=[FUNCTION_TOOL],
    )
    print(f"[agent-setup] Created agent: name={agent.name} id={agent.id}", file=sys.stderr)
    # Print ONLY the agent ID to stdout (pipeline captures this via $())
    print(agent.id)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Create or recreate 'sre-runbook-agent' in Azure AI Foundry.
Run during pipeline deploy stage. Prints the agent ID to stdout so
the pipeline can capture it and store it in the K8s secret.

Usage:
    python create_or_update_agent.py
Required env vars:
    AI_PROJECT_ENDPOINT      - https://<account>.cognitiveservices.azure.com/
    AZURE_OPENAI_API_KEY     - AI Foundry API key (used as bearer token via ApiKeyCredential)
Optional env vars:
    AZURE_OPENAI_DEPLOYMENT  - model deployment name (default: sre-assistant)

SDK note:
    azure-ai-projects stable 1.0.0 ships the agents surface under azure.ai.agents
    and requires a TokenCredential, NOT AzureKeyCredential.
    We use AzureCliCredential in the pipeline (az login already done by AzureCLI task)
    and fall back to DefaultAzureCredential for other environments.
"""
import os
import sys

from azure.ai.projects import AIProjectClient
from azure.identity import AzureCliCredential, DefaultAzureCredential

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

Run during pipeline deploy stage. Prints the agent ID to stdout so
the pipeline can capture it and store it in the K8s secret.

Usage:
    python create_or_update_agent.py
Required env vars:
    AI_PROJECT_ENDPOINT  - https://<account>.cognitiveservices.azure.com/
    AZURE_OPENAI_API_KEY - AI Foundry API key
Optional env vars:
    AZURE_OPENAI_DEPLOYMENT - model deployment name (default: sre-assistant)

SDK: azure-ai-projects==1.0.0b11
API ref:
    client.agents.list_agents()        -> AgentListResponse (.data iterable)
    client.agents.delete_agent(id)     -> void
    client.agents.create_agent(...)    -> Agent
"""
import os
import sys

from azure.ai.projects import AIProjectClient
from azure.core.credentials import AzureKeyCredential

ENDPOINT   = os.environ["AI_PROJECT_ENDPOINT"]
API_KEY    = os.environ["AZURE_OPENAI_API_KEY"]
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


def main():
    client = AIProjectClient(
        endpoint=ENDPOINT,
        credential=AzureKeyCredential(API_KEY),
    )

    # Delete any existing agent with same name (idempotent)
    # In 1.0.0b11: list_agents() returns an object; iterate .data or .value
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
    # Note: temperature is NOT a top-level parameter in 1.0.0b11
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


ENDPOINT   = os.environ["AI_PROJECT_ENDPOINT"]
API_KEY    = os.environ["AZURE_OPENAI_API_KEY"]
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


def main():
    client = AIProjectClient(
        endpoint=ENDPOINT,
        credential=AzureKeyCredential(API_KEY),
    )

    # Delete any existing agent with the same name (idempotent)
    try:
        existing = client.agents.list_agents()
        for ag in getattr(existing, 'value', []):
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
        temperature=0.2,
    )
    print(f"[agent-setup] Created agent: name={agent.name} id={agent.id}", file=sys.stderr)
    # Print ONLY the agent ID to stdout (pipeline captures this)
    print(agent.id)


if __name__ == "__main__":
    main()

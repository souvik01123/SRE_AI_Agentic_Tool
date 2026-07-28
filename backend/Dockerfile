FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY agent_tools.py .
COPY create_or_update_agent.py .

# Runbooks are mounted via Kubernetes configmap or volume at /runbooks
ENV RUNBOOK_DIR=/runbooks

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

#!/bin/bash
# Generates k8s/runbooks-configmap.yaml from all SRE_Runbooks/*.md files.
# Run locally or from the pipeline before kubectl apply.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUNBOOK_DIR="$SCRIPT_DIR/../SRE_Runbooks"
OUT="$SCRIPT_DIR/runbooks-configmap.yaml"

echo "---" > "$OUT"
echo "apiVersion: v1" >> "$OUT"
echo "kind: ConfigMap" >> "$OUT"
echo "metadata:" >> "$OUT"
echo "  name: sre-runbooks-content" >> "$OUT"
echo "  namespace: sre-runbooks" >> "$OUT"
echo "data:" >> "$OUT"

find "$RUNBOOK_DIR" -name "*.md" | sort | while read -r filepath; do
  # Key = category_filename e.g. Kubernetes_CrashLoopBackOff.md
  category=$(basename "$(dirname "$filepath")")
  filename=$(basename "$filepath")
  key="${category}_${filename}"
  echo "  $key: |" >> "$OUT"
  while IFS= read -r line; do
    echo "    $line" >> "$OUT"
  done < "$filepath"
done

echo "[ok] Generated $OUT"

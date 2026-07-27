# Debug CrashLoopBackOff

## Overview

This runbook provides a standard procedure for investigating and resolving Kubernetes pods in the **CrashLoopBackOff** state.

## Severity

| Severity | Description |
|----------|-------------|
| P1 | Production application unavailable |
| P2 | Partial service degradation |
| P3 | Non-production workload |

## Prerequisites

- kubectl access
- Namespace and pod name
- Access to logs and monitoring

## Step 1 - Identify the failing pod

```bash
kubectl get pods -A
```

## Step 2 - Describe the pod

```bash
kubectl describe pod <pod-name> -n <namespace>
```

## Step 3 - View logs

```bash
kubectl logs <pod-name> -n <namespace>
kubectl logs <pod-name> -n <namespace> --previous
```

## Step 4 - Check events

```bash
kubectl get events -n <namespace> --sort-by=.metadata.creationTimestamp
```

## Step 5 - Verify Deployment

```bash
kubectl describe deployment <deployment-name> -n <namespace>
```

## Common Root Causes

| Symptom | Cause | Resolution |
|---|---|---|
| Exit Code 1 | Application error | Check logs |
| Exit Code 137 | OOMKilled | Increase memory |
| FailedMount | Missing Secret/ConfigMap | Restore resource |
| ImagePullBackOff | Image missing | Verify image |
| Liveness probe failed | Incorrect probe | Update probe |

## Validation

```bash
kubectl get pods
```

Expected:

```
READY   STATUS
1/1     Running
```

## Escalation

Include:
- Namespace
- Pod name
- Deployment
- Image version
- Logs
- Events
- Exit code

**Version:** 1.0
**Owner:** Platform Engineering / SRE Team

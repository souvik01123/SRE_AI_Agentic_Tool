# Deployment Rollout Failed

## Purpose
This runbook helps investigate and resolve **Deployment Rollout Failed** incidents in Kubernetes.

## Symptoms
- Alert triggered
- Service degradation
- Kubernetes resource reports this condition

## Investigation

### 1. Verify current status
```bash
kubectl get pods -A
kubectl get events -A --sort-by=.metadata.creationTimestamp
```

### 2. Describe the affected resource
```bash
kubectl describe <resource>
```

### 3. Review logs
```bash
kubectl logs <pod-name> --previous
```

### 4. Validate configuration
- Deployment
- ConfigMaps
- Secrets
- Resource requests/limits
- Networking

## Common Causes
| Cause | Resolution |
|---|---|
| Configuration issue | Correct configuration |
| Resource exhaustion | Increase or optimize resources |
| Image/Application issue | Redeploy fixed version |
| Infrastructure issue | Escalate to platform team |

## Recovery
1. Fix root cause.
2. Restart or redeploy workload.
3. Validate application health.

## Validation
```bash
kubectl get all -n <namespace>
```

Expected: Resource is healthy and application is available.

## Escalation
Include logs, events, namespace, resource name, deployment version, and timestamps.

**Version:** 1.0
**Owner:** Platform Engineering / SRE Team

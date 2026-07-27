# DNS Resolution Failure

## Overview
Standard troubleshooting guide for **DNS Resolution Failure**.

## Symptoms
- Alert fired
- Service degradation

## Investigation
1. Identify affected workload.
2. Review Kubernetes events.
3. Describe resource.
4. Review logs.
5. Validate configuration.

```bash
kubectl describe <resource>
kubectl get events -A --sort-by=.metadata.creationTimestamp
kubectl logs <pod> --previous
```

## Recovery
- Resolve root cause
- Restart workload if required
- Validate application health

## Related Runbooks
- [[CrashLoopBackOff]]
- [[ImagePullBackOff]]
- [[OOMKilled]]

---
Owner: Platform Engineering
Version: 1.0

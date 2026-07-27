# \# Kubernetes SRE Runbooks

# 

# \## Overview

# 

# This repository contains a collection of Kubernetes and Azure Kubernetes Service (AKS) operational runbooks for Site Reliability Engineers (SREs), DevOps Engineers, and Platform Engineers.

# 

# The runbooks provide standardized troubleshooting procedures for common infrastructure and application issues, helping teams diagnose incidents, reduce Mean Time to Resolution (MTTR), and follow consistent operational practices.

# 

# \## Repository Structure

# 

# ```

# .

# ├── README.md

# ├── Pod is ImagePullBackOff.md

# ├── Pod is Pending.md

# ├── Pod is OOMKilled.md

# ├── Pod is Evicted.md

# ├── Pod is Terminating.md

# ├── Pod is in CrashLoopBackOff.md

# ├── Node is NotReady.md

# ├── Deployment Rollout Failed.md

# ├── PVC Pending.md

# ├── Ingress Not Working.md

# ├── Service Not Reachable.md

# ├── High CPU Usage.md

# ├── High Memory Usage.md

# ├── DNS Resolution Failure.md

# ├── Certificate Expired.md

# └── Container Creating.md

# ```

# 

# \## Purpose

# 

# Each runbook includes:

# \- Symptoms

# \- Investigation steps

# \- Kubernetes commands

# \- Common root causes

# \- Recovery actions

# \- Validation steps

# \- Escalation guidance

# 

# \## Intended Audience

# 

# \- Site Reliability Engineers (SRE)

# \- DevOps Engineers

# \- Platform Engineers

# \- Kubernetes Administrators

# \- On-call Engineers

# 

# \## How to Use

# 

# 1\. Identify the issue affecting the workload.

# 2\. Open the corresponding runbook.

# 3\. Follow the investigation steps in order.

# 4\. Apply the recommended remediation.

# 5\. Validate service recovery.

# 6\. Escalate if the issue persists.

# 

# \## Best Practices

# 

# \- Verify changes in a non-production environment where possible.

# \- Capture logs and events before restarting workloads.

# \- Record remediation actions in the incident ticket.

# \- Link the resolved incident to the relevant runbook for future reference.

# 

# \## Version

# 

# \*\*Version:\*\* 1.0

# 

# \*\*Maintained By:\*\* Platform Engineering / SRE Team




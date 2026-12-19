# Phase 7 infrastructure

[public.yaml](public.yaml) defines one read-only Sydney demonstration stack. Its table is retained on deletion. The stack does not create ECR, Amplify Hosting or any data. The root Dockerfile and amplify.yml supply build instructions.

Follow the [deployment runbook](../docs/deployment.md) after separate authorization. See [local verification](../docs/testing.md) for offline checks. No stack has been deployed.

# WarmGrid infrastructure

[public.yaml](public.yaml) defines the Sydney demonstration stack with writes limited to temporary visitor partitions. Its table is retained on deletion. The stack does not create ECR, Amplify Hosting or any data. The root Dockerfile and amplify.yml supply build instructions.

Follow the [deployment runbook](../docs/deployment.md) after separate authorization. See [local verification](../docs/testing.md) for offline checks. The live Lambda image and session policy were updated directly. See the runbook before reconciling stack drift.

# Planned Lambda deployment

Phase 3.1 runs locally. This plan creates no infrastructure and requires separate approval before provisioning, pushing an image to Amazon ECR or deploying code. The application currently accepts only loopback DynamoDB endpoints. Setting `WARMGRID_ENV=production` does not enable AWS access.

## Packaging and release

1. Build a single-architecture **Linux x86-64** image (`linux/amd64`) for **AWS Lambda Python 3.12**. Use the [AWS Python 3.12 base image](https://docs.aws.amazon.com/lambda/latest/dg/python-image.html) (`public.ecr.aws/lambda/python:3.12`, Amazon Linux 2023) pinned to a reviewed digest. The [local packaging check](../docs/allocation-engine.md#lambda-compatibility) measured 294 MiB of installed dependencies, above the Lambda zip package limit.
2. Resolve and lock all runtime dependencies for Linux x86-64, including the OR-Tools native wheels. Install them together in a clean build. Copy only application code and required libraries into the final image. Exclude the Windows virtual environment, tests, local settings, snapshots and signing material. Run `pip check`, import the native solver, solve the six-person fixture and test the handler with a read-only filesystem and temporary storage under `/tmp`.
3. Add and test an ASGI adapter for FastAPI behind API Gateway. Preserve the request body, status codes, structured errors and `Idempotency-Key` header. Keep the benchmark route disabled. Verify the API through a staging endpoint with independent invocations and cold starts before promotion.
4. Publish the scanned image to a private [Amazon ECR repository in the Lambda function's Region](https://docs.aws.amazon.com/lambda/latest/dg/images-create.html). Keep deployment planning in the project region `ap-southeast-2`. Record the immutable digest with the Git revision. Configure Lambda for `x86_64` and deploy a version pinned to that digest. Promote through a version alias and retain a tested rollback version compatible with the shared data format.

## Data and approval boundaries

- Provide a separately reviewed AWS connector using the Lambda execution role and SDK credential chain. Keep the current local connector and its loopback restriction for development. Never package a workstation profile, emulator endpoint or credentials.
- Have a separate migration role verify the [table and index](../docs/architecture.md#local-data-model) and enable TTL on numeric `expires_at`. Limit the runtime role to required data operations on that table and index plus scoped logging. Keep schema changes out of request handlers.
- All instances must share the table, policy settings and synchronized clocks. Preview writes only expiring metadata. Check expiry in the application and keep proposal consumption, allocation, inventory, request, audit and receipt writes atomic. Keep receipts independent of proposal expiry and define their retention before launch.
- Require authenticated, authorized reviewers and bind each explicit approval and retry to the verified identity. The simulated reviewer UUID is currently supplied by the caller. Do not accept real records or enable dispatch until the access and privacy reviews are complete.

## Readiness checks

Measure initialization latency, solver memory, table throughput and contention with realistic concurrency. Review the shared `Proposal` partition, inventory queries and response sizes under load. Bound the solver budget inside the Lambda and API Gateway timeouts. Recheck cleanup races, retries after lost responses and rollback with outstanding proposals. Plan redacted CloudWatch logs with retention and alarms for latency, errors, throttles and transaction conflicts. Review costs and spending limits before any provisioning.

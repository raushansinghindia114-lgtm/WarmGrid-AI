# Sydney public demo runbook

**Prepared only. Stop before provisioning until Phase 8 is authorized.** All commands in the release section can affect AWS or incur charges. Use [local checks](testing.md) first.

## Scope and prerequisites

Use AWS Settings → View all projects → Overview → Additional Info to verify the selected Region is `ap-southeast-2`. Confirm the project ID against the `warmgrid` profile. Check plan, credit expiry and remaining spend in AWS Settings → Billing. AWS lists [the target services and CloudFormation for the Free plan](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html). [Managed project policies](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html) still apply, including regional restrictions and potential usage blocks. Service listing does not establish effective permissions, quotas or zero cost. Use one project and one Region. No StackSets, replication or Lambda@Edge.

- Require separate release approval, a scanned immutable image, permission to create the named resources and pass the execution role, and approval to connect the repository to Amplify Hosting. Check for conflicting names before creating anything.
- Create one private ECR repository and one Amplify Hosting app with a main branch. The [CloudFormation template](../infrastructure/public.yaml) manages one on-demand table with one GSI, a log group, one role with inline permissions, one image function, and one HTTP API with integration, route, invoke permission and default stage.
- The role trusts Lambda only. It gets `dynamodb:GetItem` and `dynamodb:Query` on the synthetic table and by_state index plus `logs:CreateLogStream` and `logs:PutLogEvents` on this function's log group. API Gateway invocation is scoped to this API. Verify Lambda can retrieve the image via the [ECR repository policy](https://docs.aws.amazon.com/lambda/latest/dg/images-create.html). Grant no runtime provisioning, writes, scans or Bedrock privileges.
- The stack creates an empty retained table. Arrange a separate reviewed, one-time synthetic import before publishing. Export only the four domain types from `backend.app.seed.fixtures(now())` via `backend.app.repository.item_for`. Check source labels and counts (30 shelters, 50 requests, 20 volunteers and 5 recommendations). Use a separate operator with conditional PutItem on the empty synthetic table only, checking attribute_not_exists(id). Never copy local databases, real snapshots or reports. There is no automated cloud loader. The app and local CLI must never seed production.
- No identity service or real dispatch is provided. Public access is read-only with fixed simulated multilingual examples. Use the local demo for last-bed races, stale proposals, interactive reporting, benchmarks and human approval. The local demo uses temporary tables and process-local timers that cannot isolate distributed users. Future public writes need authenticated roles, session isolation, retention and abuse controls. Future paid AI requires explicit approval, a shared quota, an invocation policy scoped to the approved model and independent testing. Open-Meteo would need outbound HTTPS and provider review. Neither live service is enabled.

## Configuration

| Setting | Public demo |
| --- | --- |
| WARMGRID_ENV (application environment) | production |
| AWS_REGION | Lambda supplies ap-southeast-2. Omit AWS_PROFILE, AWS_DEFAULT_PROFILE and static keys. |
| DYNAMODB_TABLE | warmgrid-public-synthetic. Omit DYNAMODB_ENDPOINT_URL entirely. |
| CORS_ALLOWED_ORIGINS | JSON array of exact HTTPS origins. The stack sets one Amplify origin without a trailing slash. FastAPI handles preflight. |
| AI_MODE, WEATHER_MODE | mock, simulated. Live values fail startup. No server secret. |
| BEDROCK_MODEL_ID | Inactive default amazon.nova-micro-v1:0. No runtime grant. |
| ENABLE_DEMO, LOG_LEVEL | true, INFO. False disables fixed examples too. |
| SOLVER_TIMEOUT_SECONDS | 2, one worker. Public preview is limited to a single synthetic group and site. |
| VITE_API_BASE_URL | Public Amplify build variable set to the stack ApiBase output including /api/v1. Rebuild whenever it changes. |

## Release commands for later approval only

Use PowerShell from a clean checkout with AWS CLI v2 and Docker. Use [the Lambda image build](testing.md) on that checkout. Review dependencies, pin the release digest and retain the prior digest. Use the repository creation command only once.

```powershell
$env:AWS_PROFILE = 'warmgrid'
$env:AWS_REGION = 'ap-southeast-2'
$env:AWS_DEFAULT_REGION = $env:AWS_REGION
aws sts get-caller-identity
aws freetier get-account-plan-state
aws lambda get-account-settings --query AccountLimit
$project = aws sts get-caller-identity --query Account --output text
$registry = "$project.dkr.ecr.ap-southeast-2.amazonaws.com"
aws ecr create-repository --repository-name warmgrid-api --image-tag-mutability IMMUTABLE --image-scanning-configuration scanOnPush=true
aws ecr get-login-password | docker login --username AWS --password-stdin $registry
$rev = git rev-parse HEAD
docker tag warmgrid-api:phase7 "$registry/warmgrid-api:$rev"
docker push "$registry/warmgrid-api:$rev"
docker logout $registry
aws ecr describe-image-scan-findings --repository-name warmgrid-api --image-id imageTag=$rev
$digest = aws ecr describe-images --repository-name warmgrid-api --image-ids imageTag=$rev --query 'imageDetails[0].imageDigest' --output text
```

Stop on any failure or unresolved scan findings. Reserve the Amplify branch origin first, keeping publication off. Set `$origin` to its actual HTTPS origin. Run the following initially with the change set unexecuted. Inspect the plan, especially replacements and permissions. After approval execute that change set in CloudFormation and wait for completion. Reuse this stack for updates.

```powershell
aws cloudformation deploy --stack-name warmgrid-public --template-file infrastructure/public.yaml --capabilities CAPABILITY_IAM --parameter-overrides ImageUri="$registry/warmgrid-api@$digest" WebOrigin="$origin" --no-execute-changeset
aws cloudformation describe-stacks --stack-name warmgrid-public --query 'Stacks[0].Outputs'
aws dynamodb describe-time-to-live --table-name warmgrid-public-synthetic
```

Set the Amplify repository root to the checkout root. [amplify.yml](../amplify.yml) builds with Node 22 and publishes frontend/dist. Set the public API URL and configure an [SPA 200 rewrite](https://docs.aws.amazon.com/amplify/hosting/userguide/redirect-rewrite-examples.html) from `</^[^.]+$/>` to `/index.html` for extensionless routes. Keep asset requests unchanged. Complete the synthetic import before sharing. Set `$base` to ApiBase, then verify the following.

```powershell
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ai/status"
Invoke-RestMethod "$base/shelters?limit=2"
Invoke-RestMethod "$base/dashboard/summary"
curl.exe -i -X OPTIONS "$base/demo/analyze-report" -H "Origin: $origin" -H "Access-Control-Request-Method: POST"
curl.exe -i -X POST "$base/benchmarks/run"
```

Expect public database, mock AI, simulated weather, valid counts, exact allowed origin and 403 for benchmarks. Check /docs is absent at the API root. Refresh /map and /demo on Amplify. Test fixed examples, CORS denial, app errors, map tile loading and actual cold and warm durations before sharing. Never use public personal data.

## Controls and recovery

Start with 1024 MiB and 25 seconds for Lambda, 29 seconds at the integration. Local memory observations are samples. Monitor Duration, Init Duration, Max Memory Used, Errors, Throttles, API 4xx/5xx, DynamoDB throttles and log volume. The backend limits bodies to 128 KiB and report text to 1,500 characters. Local proposals are limited to 1,000 groups, 1,000 shelters, 60,000 combinations and 320 KiB of pair metadata. Confirmations allow at most 20 placements. Weather cache entries expire after 300 seconds by default. The local authenticated Bedrock route allows three submissions per minute per process by default and at most one correction retry. This local limit is insufficient for a distributed public endpoint.

The [HTTP API target](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-throttling.html) is 5 requests/s and burst 15 for parallel directory loads. Use Concurrency=5 if [regional capacity permits reservation](https://docs.aws.amazon.com/lambda/latest/dg/configuration-concurrency.html). Default 0 in the template omits this property. Monitor costs before opening public access. Throttles are best effort. The table and index each target 100 read and 10 write units/s maximum. Cap logs at seven days. Review Lambda duration and requests, API requests, read amplification, storage, ECR images, builds, egress, hosting, logs and any future inference charges. Review tile usage terms. Nothing here guarantees a hard spending ceiling.

On failure suspend publication and restrict the API independently. Reapply the previous image digest and compatible template, restore the prior Amplify build and origin, and repeat checks. Do not reset data. After teardown approval disconnect Amplify, delete the stack, verify API, role, function and logs are gone, then review the retained table, ECR digests and repository separately before deleting them. Retained resources can cost money and block a same-name recreation.

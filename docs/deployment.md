# Sydney public demo runbook

## Interactive visitor update

Build the hosted frontend with `VITE_VISITOR_SESSIONS=true` and the existing `VITE_API_BASE_URL`. Use only synthetic data. Verify approval, replay, reload, isolation in a separate browser profile and release. Without a session, shared writes must still return 403. Use the [architecture notes](architecture.md) for session expiry and limits.

The Lambda release uses ECR tag `visitor-b329874f5a8c`. CloudFormation rejected its update credentials and rolled back. The Lambda image and the role’s `WarmGridTemporaryVisitorWrites` inline policy were updated directly. The stack still references the prior release. Reconcile the image parameter and role policy with the revised template before the next stack operation. To roll back, restore the prior frontend, restore the previous Lambda image digest, and remove only the visitor write policy. Leave the shared data intact. The scan still reports 24 high findings. Keep this temporary and demo-only.

## Original read-only release

Phase 8 uses one Sydney project and manual Amplify hosting. Release commands can affect AWS or incur charges. Use [local checks](testing.md) first.

[Open WarmGrid AI](https://main.d272owyxhor855.amplifyapp.com) · [Backend health](https://nylf2nup8e.execute-api.ap-southeast-2.amazonaws.com/api/v1/health)

The public release uses Amplify manual hosting on main, stack warmgrid-public and private repository warmgrid-api. Backend tag `git-6abc6b658718` resolves to `sha256:ddfc8a711206a5a7ee0a7c6708f9f6e206fee98012249b5b70c8639cc0c21d2e`. No provisioned or reserved concurrency. The project limit was 10. AWS measured 3198 ms of initialization and 97 ms handler time on first health invocation, then 3.48 ms handler time on the second. The public dashboard excludes 57 free places in closed shelters, leaving 1487 available of 3260.

**Security limitation.** The release proceeded with unresolved base-image findings despite the earlier runbook stop condition. ECR basic scanning reported 24 high, 23 medium, 7 low and one unclassified finding, including glibc, RPM, SQLite and Kerberos packages. Keep the demo temporary and refresh, rescan and review the base image before extending its use. The execution role has no write or inference permission. The public endpoint still consumes resources. No authentication or guarantee against abuse is provided.

## Verification on 19 December 2026

A signed-out Chrome context opened all nine paths directly over HTTPS. Desktop and mobile checks covered the map, directories, comparison selectors, analytics charts and fixed Demo Lab approval preview. CloudWatch showed 161 Lambda invocations with zero errors or throttles at the last check. This is a sample, not an uptime guarantee. DynamoDB still held 105 items afterwards. CORS allowed the exact site origin and rejected a different origin. Benchmarks, report submission, reservation confirmation, transaction exercises and paid analysis were denied. The first isolated demo took about 24 seconds over HTTP. It can approach the integration timeout on cold starts.

The frontend release uses the managed Amplify address and manual ZIP upload, with no GitHub connection. Two router fallback constants mention localhost in the compiled JavaScript. The configured service origin is the deployed HTTPS API and browser checks found no loopback requests.

## Scope and prerequisites

Use AWS Settings → View all projects → Overview → Additional Info to verify the selected Region is `ap-southeast-2`. Confirm the project ID against the `warmgrid` profile. Check plan, credit expiry and remaining spend in AWS Settings → Billing. AWS lists [the target services and CloudFormation for the Free plan](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html). [Managed project policies](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html) still apply, including regional restrictions and potential usage blocks. Service listing does not establish effective permissions, quotas or zero cost. Use one project and one Region. No StackSets, replication or Lambda@Edge.

- Require separate release approval, a scanned immutable image, permission to create the named resources and pass the execution role, and permission to publish the manual artifact. Check for conflicting names before creating anything.
- Create one private ECR repository and one Amplify Hosting app with a main branch. The [CloudFormation template](../infrastructure/public.yaml) manages one on-demand table with one GSI, a log group, one role with inline permissions, one image function, and one HTTP API with integration, route, invoke permission and default stage.
- The role trusts Lambda only. It gets `dynamodb:GetItem` and `dynamodb:Query` on the synthetic table and by_state index plus `logs:CreateLogStream` and `logs:PutLogEvents` on this function's log group. API Gateway invocation is scoped to this API. Verify Lambda can retrieve the image via the [ECR repository policy](https://docs.aws.amazon.com/lambda/latest/dg/images-create.html). The separate visitor policy allows PutItem and ConditionCheckItem only for partition keys starting with `Sim#`. Grant no runtime provisioning, shared inventory writes, scans or Bedrock privileges.
- Use the reviewed operator importer below only on the stack-owned table. It reproduces the 105 synthetic fixtures using the stack creation time, verifies existing payloads, uses conditional inserts and reads back the result. It cannot replace differing data. The deployed app never seeds.
- No identity service or real dispatch is provided. Visitors can review, reserve and release synthetic placements inside their own sessions. Use the local demo for last-bed races, stale proposal exercises and benchmark execution. The local demo uses temporary tables and process-local timers that cannot isolate distributed users. Shared production writes need authenticated roles, session isolation, retention and abuse controls. Future paid AI requires explicit approval, a shared quota, an invocation policy scoped to the approved model and independent testing. Open-Meteo would need outbound HTTPS and provider review. Neither live service is enabled.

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

## Release commands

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
$rev = "git-$(git rev-parse --short=12 HEAD)"
docker buildx build --platform linux/amd64 --provenance=false --load -t warmgrid-api:phase7 .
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

Use a manual static upload from the checkout root. [amplify.yml](../amplify.yml) builds with Node 22 and publishes frontend/dist. Set the public API URL and configure an [SPA 200 rewrite](https://docs.aws.amazon.com/amplify/hosting/userguide/redirect-rewrite-examples.html) from `</^[^.]+$/>` to `/index.html` for extensionless routes. Keep asset requests unchanged. Complete the synthetic import before sharing. Set `$base` to ApiBase, then verify the following.

```powershell
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ai/status"
Invoke-RestMethod "$base/shelters?limit=2"
Invoke-RestMethod "$base/dashboard/summary"
curl.exe -i -X OPTIONS "$base/demo/analyze-report" -H "Origin: $origin" -H "Access-Control-Request-Method: POST"
curl.exe -i -X POST "$base/benchmarks/run"
```

Expect public database, mock AI, simulated weather, valid counts, exact allowed origin and 403 for benchmarks. Check /docs is absent at the API root. Refresh /map and /demo on Amplify. Test fixed examples, CORS denial, app errors, map tile loading and actual cold and warm durations before sharing. Never use public personal data.

## Manual release and rollback

Set `$project` to the independently confirmed project ID. Run from the root with the Sydney profile above. Use only the synthetic demonstration stack. The Amplify manual deployment wizard accepts a ZIP containing index.html at the root. Keep signed upload links private.

```powershell
.\.venv\Scripts\python.exe -m scripts.seed_public --confirm-project $project
$env:VITE_VISITOR_SESSIONS = 'true'
$env:VITE_API_BASE_URL = 'https://nylf2nup8e.execute-api.ap-southeast-2.amazonaws.com/api/v1'
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
Compress-Archive -Path frontend/dist/* -DestinationPath data/warmgrid-release.zip
```

Publish the reviewed ZIP to warmgrid-ai main through Amplify Hosting. Use the default managed HTTPS and caching with Vite hashed assets. For rollback upload the last verified ZIP and redeploy the stack with the previous digest and exact WebOrigin. Keep the table. Verify health and all routes again. Demo Lab uses simulated AI and weather. For a genuine recording, run the opt-in local synthetic verification in [AI evaluation](ai-evaluation.md) only with separate inference approval. Label transactional race and replanning footage as local.

## Controls and recovery

Start with 1024 MiB and 25 seconds for Lambda, 29 seconds at the integration. Local memory observations are samples. Monitor Duration, Init Duration, Max Memory Used, Errors, Throttles, API 4xx/5xx, DynamoDB throttles and log volume. The backend limits bodies to 128 KiB and report text to 1,500 characters. Local proposals are limited to 1,000 groups, 1,000 shelters, 60,000 combinations and 320 KiB of pair metadata. Confirmations allow at most 20 placements. Weather cache entries expire after 300 seconds by default. The local authenticated Bedrock route allows three submissions per minute per process by default and at most one correction retry. This local limit is insufficient for a distributed public endpoint.

The [HTTP API target](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-throttling.html) is 5 requests/s and burst 15 for parallel directory loads. Use Concurrency=5 if [regional capacity permits reservation](https://docs.aws.amazon.com/lambda/latest/dg/configuration-concurrency.html). Default 0 in the template omits this property. Monitor costs before opening public access. Throttles are best effort. The table and index each target 100 read and 10 write units/s maximum. Cap logs at seven days. Review Lambda duration and requests, API requests, read amplification, storage, ECR images, builds, egress, hosting, logs and any future inference charges. Review tile usage terms. Nothing here guarantees a hard spending ceiling.

On failure suspend publication and restrict the API independently. Reapply the previous image digest and compatible template, restore the prior Amplify build and origin, and repeat checks. Do not reset data. After teardown approval disconnect Amplify, delete the stack, verify API, role, function and logs are gone, then review the retained table, ECR digests and repository separately before deleting them. Retained resources can cost money and block a same-name recreation.

### After judging only

In AWS Settings check Billing, plan and credits. Review Cost Explorer for ECR storage, requests, execution, logs and hosting transfer. Consider a $5 monthly cost budget with 50%, 80% and 100% email notifications if available. Notifications are delayed and cannot cap spending. No budget was created.

Review the profile, project, branch and image list before destructive actions. The retained table and private repository require separate deletion. Never use these commands during judging. Stop on errors and confirm no other resources use this repository.

```powershell
aws sts get-caller-identity
$app = aws amplify list-apps --query "apps[?name=='warmgrid-ai'].appId | [0]" --output text
aws amplify delete-app --app-id $app
aws cloudformation delete-stack --stack-name warmgrid-public
aws cloudformation wait stack-delete-complete --stack-name warmgrid-public
aws dynamodb delete-table --table-name warmgrid-public-synthetic
aws ecr list-images --repository-name warmgrid-api
aws ecr batch-delete-image --repository-name warmgrid-api --image-ids imageTag=git-6abc6b658718
aws ecr delete-repository --repository-name warmgrid-api
```

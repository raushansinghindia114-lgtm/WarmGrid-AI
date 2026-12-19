# Phase 7 local verification

Use synthetic data only. Install the [development dependencies](../README.md) and Chrome. Run these PowerShell commands at the repository root. Do not change private environment files or run the live evaluator.

```powershell
$env:WARMGRID_ENV = 'development'
$env:AWS_REGION = 'ap-southeast-2'
$env:AI_MODE = 'mock'
$env:WEATHER_MODE = 'simulated'
docker compose up -d dynamodb
$env:WARMGRID_TEST_LOCAL = '1'
.\.venv\Scripts\python.exe -m pytest backend -p no:cacheprovider -q
Remove-Item Env:WARMGRID_TEST_LOCAL
Push-Location frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
npm.cmd run test:browser
Pop-Location
```

Use `scripts/smoke.ps1` with the [two development servers](../README.md) running. Playwright builds dist-e2e in production mode, uses Vite preview on 5186 and an isolated API on 8016, and deletes its own DynamoDB Local table. The app uses simulated weather and mock AI. Screenshots and diagnostics stay under ignored data/phase7. Expect public tile delivery to depend on network availability. Never include private configuration in a Vite variable.

## Lambda emulator

Docker Desktop must support Linux x86-64. Build one architecture following [AWS guidance](https://docs.aws.amazon.com/lambda/latest/dg/python-image.html). Use the Compose network name from `docker network ls` if the checkout directory differs from WH. Keep port 9000 free.

```powershell
docker buildx build --platform linux/amd64 --provenance=false --load -t warmgrid-api:phase7 .
docker image inspect warmgrid-api:phase7 --format '{{.Size}} {{.Os}} {{.Architecture}}'
$env:WARMGRID_NETWORK = 'wh_default'
.\.venv\Scripts\python.exe -m scripts.check_lambda
uvx --from cfn-lint cfn-lint -r ap-southeast-2 -t infrastructure/public.yaml
```

The script starts two successive instances of the official runtime emulator with read-only roots and writable /tmp. It posts API Gateway v2 events to loopback and checks CORS, query and path parameters, validation, missing records, mock extraction, disabled weather, previews, restart, confirmation, retry, release and conflict recovery. It uses 127.0.0.1:8001 on the host and dynamodb:8000 only on the Compose network. Both require sharedDb. A random warmgrid-rie-* table is removed on normal exit and handled failures. If interrupted, inspect Docker and that run's table before cleanup. Never redirect the test to a hosted endpoint. An invalid production configuration should fail before accessing storage.

## Observations on 19 December 2026

- Windows 11, Ryzen 5 4600H, 12 logical CPUs, Docker Desktop Linux amd64. Python 3.12, one solver worker with a five-second solver limit. The image was 1,181,694,137 bytes according to Docker. Linux wheels passed pip check and native CP-SAT execution.
- Local pytest passed 196 tests including real emulator races. These cover revision checks, family and accessibility constraints, proposal expiry, exactly-once release, audit and retry records, solver timeout, unavailable storage, provider failures and guardrails. Vitest passed 28 tests. Ruff, ESLint, TypeScript, Vite, smoke and regional CloudFormation lint passed.
- The production Vite build with a placeholder HTTPS API URL had 30 files totaling 1,412,674 bytes (630,361 bytes compressed individually with gzip, including fonts and lazy chunks). No backend secret markers or development API URL surfaced. Two localhost literals are router URL fallbacks. The actual Amplify origin and rewrite need staging verification.
- The packaged public configuration was also exercised with a dependency override to disposable DynamoDB Local. Denied actions returned 403, the schema returned 404, fixed scenario A recommended four people and the inventory stayed at 105 records. A mocked weather timeout returned unavailable. Cloud SDK connection arguments were tested with a mock.

### Emulator timings

Wall time from local Python HTTP submission to response decoding, including Docker networking. Initial health includes module initialization after the container starts. This is a single local sequence with cold imports and caches, not an AWS measurement or service-level target.

| Operation | Milliseconds |
| --- | ---: |
| First health in each fresh process | 2,677.9 / 893.5 |
| Subsequent health | 65.1 / 11.7 / 12.6 |
| Dashboard with seed and 100 additional requests | 709.5 |
| List two shelters | 297.9 |
| First mocked report | 1,759.7 |
| 100 groups × 30 sites, first solver use | 3,273.7 (engine 3,094.255) |
| One group × 30 sites, warm | 168.2 (engine 5.688) |
| Confirm after restart / repeat same key | 243.2 / 168.9 |
| Cancel / reject stale proposal / replan | 122.6 / 162.2 / 183.2 |

Docker reported 129.5 MiB used of 1.916 GiB after replanning in the second container. This sample does not measure peak memory. The first large call includes the deferred OR-Tools import. Concurrent browser requests can take several seconds locally. Recheck actual duration, concurrency, memory and capacity in staging.

### Browser evidence

All nine Playwright tests passed. Screenshots from the run remain local in data/phase7. Chrome exercised the nine pages, direct entry, map reload, five viewport sizes, filters, loading and error recovery. The public-mode test overrides only the browser status response. Server-side permissions are checked independently. An external basemap request stalled during a screenshot run. The map now warns after eight seconds and keeps markers available. External tile delivery remains a demo dependency.

| Scenario | Observed local result |
| --- | --- |
| Hinglish family | Count correction checked, coordinates confirmed, simulated weather, explicit review, preview and approval. Free beds 40 → 36 → 40 after cancellation. |
| Comparison | Greedy 2/6, optimized 6/6. Capacity checks passed. Reset and repeated comparison agreed. |
| Last bed | One approved and one conflict, no remaining bed. |
| Changed inventory | Stale approval rejected. Fresh approval moved the group from Pitampura to Shalimar Bagh, 145 → 142 free beds. |

The automated suite uses mock inference and local data. The Analytics snapshot comes from a separate historical live evaluation. See the [evaluation guide](ai-evaluation.md) for the distinction between extraction and semantic scores.

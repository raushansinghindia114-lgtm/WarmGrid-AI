# WarmGrid AI

During a cold wave, the closest shelter might have two beds left for a family of four. WarmGrid explores how a coordinator could find a suitable placement while keeping the group together.

[Try the public demo](https://main.d272owyxhor855.amplifyapp.com) · [Local setup](#local-setup) · [Architecture](docs/architecture.md) · [Testing](docs/testing.md)

**Hackathon simulation only.** Use synthetic data only. No real dispatch or shelter bookings. The hosted planner runs OR-Tools with simulated AI and weather. Reservations affect only your browser's two-hour session. Live Bedrock remains an authenticated local option.

## Try it in a minute

1. Open [AI Report](https://main.d272owyxhor855.amplifyapp.com/report), choose **Hinglish sample** and analyze it. Review the group details, choose a simulated location and approve the request.
2. Click **Plan allocation** or open [Allocation Engine](https://main.d272owyxhor855.amplifyapp.com/allocation) directly. Select reviewed groups and choose **Generate preview**. Click **Approve** and **Confirm reservation**. Check the available beds in Overview. Return to confirmed reservations and cancel to release the beds.
3. In [Analytics](https://main.d272owyxhor855.amplifyapp.com/analytics), compare greedy and optimized placements. Scroll down for the saved Bedrock results. Use **Reset simulation** to start fresh.

| Synthetic Delhi overview | Interactive allocation preview |
| --- | --- |
| ![Map and request queue](docs/overview.png) | ![Proposed placements](docs/allocation.png) |

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## How it works

```mermaid
flowchart LR
  subgraph Public demo in Sydney
    A[React on Amplify] --> B[API Gateway] --> C[FastAPI and OR-Tools on Lambda]
    E[ECR image] -.-> C
    C -->|Preview| H[Human review]
    H -->|Confirm or cancel| C
    C -->|Isolated transactions| D[(DynamoDB)]
    C --> F[CloudWatch logs]
  end
  subgraph Local simulation
    G[Report review] --> L[OR-Tools proposal] --> I[Human approval] --> J[(DynamoDB Local)]
    K[Optional Bedrock extraction] --> G
  end
```

The model suggests facts from a report. Deterministic rules check the evidence. The planner considers capacity and group requirements. A recommendation holds no beds until a reviewer approves it.

## What we measured

- In one synthetic accessibility scenario with 1,000 requests, OR-Tools placed 2,597 people versus 2,420 for greedy placement. [All benchmark scenarios](docs/allocation-engine.md#measured-benchmark)
- On 30 synthetic reports, the Bedrock workflow made 25 correct response decisions (83.33%). Only 17 reports yielded validated extractions. Asking for clarification or rejecting unsafe input can be the right decision. [Evaluation and limitations](docs/ai-evaluation.md)

Solo project built with ChatGPT and Codex assistance on design, code, tests, synthetic examples and documentation. The public deployment has unresolved image scan findings and lacks production authentication. [Deployment notes](docs/deployment.md)

<details>
<summary>Developer reference and local commands</summary>

## Private live verification

Use the root ignored `.env` for local opt-in. Set `AWS_PROFILE=warmgrid`, `AWS_REGION=ap-southeast-2`, `AWS_DEFAULT_REGION=ap-southeast-2`, `BEDROCK_MODEL_ID=amazon.nova-micro-v1:0` and `AI_MODE=live`. Shell overrides take precedence. The local HTTP endpoint also requires a private `BEDROCK_API_SECRET` of 32 or more characters. Never put it into Vite. The browser supports manual input in this mode. Only an authenticated local client or the explicitly paid [synthetic verifier](docs/ai-evaluation.md) should invoke Bedrock. A failed extraction requires manual input. No automatic switch to fixtures occurs.

For benchmark commands, recovery and the optional offline Analytics export, see [Bedrock evaluation](docs/ai-evaluation.md). The reviewed numeric snapshot ships by default.

## What runs today

| Component | Implementation | Local address |
| --- | --- | --- |
| Coordinator dashboard | React, TypeScript, Vite, Tailwind CSS | [127.0.0.1:5173](http://127.0.0.1:5173/) |
| Backend and health endpoint | Python 3.12, FastAPI, Pydantic, Uvicorn | [127.0.0.1:8000/health](http://127.0.0.1:8000/health) |
| Interactive API docs | FastAPI OpenAPI UI | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| Database | DynamoDB Local in Docker Compose | `http://127.0.0.1:8001` |
| Tests | Pytest and HTTPX, Vitest and Testing Library | Run locally with the commands below |

## Repository layout

```
.
├── backend/
│   ├── app/             Models, routes, services, database and CLI
│   ├── tests/           Pytest suite with Moto and HTTPX
│   └── requirements*.txt
├── frontend/
│   ├── public/          Local logo and winter illustration
│   ├── src/             Dashboard, maps, workflow, API client and tests
│   └── vite.config.ts   React, Tailwind, API proxy and Vitest
├── infrastructure/      Sydney public CloudFormation template
├── scripts/             Smoke check, DUSIB importer and benchmarks
├── data/                Data rules and ignored local reports
├── docs/architecture.md Current design and future boundaries
├── compose.yaml         Local DynamoDB container and volume
├── AGENTS.md            Contribution rules and phase limits
└── .env.example         Safe local configuration defaults
```

## Local setup

Start Docker Desktop with Linux containers for the data APIs. Use Python **3.12**, Node.js **22.12 or newer in the 22.x line**, and npm. The initial build was verified on Windows with Python 3.12.10, Node.js 22.15.1, and npm 10.9.2. Use two terminals, each initially opened at the repository root. PowerShell examples use `npm.cmd` so they also work where PowerShell blocks the npm script shim.

### 1. Install dependencies

```powershell
py -3.12 --version
node --version
npm.cmd --version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
Set-Location frontend
npm.cmd ci
Set-Location ..
```

If `py -3.12` is unavailable, install Python 3.12 first. With the Windows Python install manager, use `py install 3.12`. Keep the version explicit when several interpreters are installed. On an already configured checkout you can skip environment creation. No activation is required when using the virtual environment executable directly.

On macOS or Linux, use `python3.12 -m venv .venv`, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`, `Set-Location` with `cd`, and `npm.cmd` with `npm`.

### 2. Configure optional settings

Defaults work without a file. For local overrides, copy `.env.example` to `.env` in the repository root if you do not already have one.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `WARMGRID_ENV` | `development` | Accepted values are `development`, `test`, and `production`. |
| `AWS_PROFILE` | `warmgrid` | Local SDK profile. A missing profile gets an empty in-memory configuration. |
| `AWS_REGION` | `ap-southeast-2` | Project region used by boto3. Keep the demo on mock AI. Live checks use the direct Sydney Nova Micro model. |
| `DYNAMODB_ENDPOINT_URL` | `http://127.0.0.1:8001` | HTTP loopback endpoint with an explicit port. |
| `DYNAMODB_TABLE` | `warmgrid-local` | Local table name. Use another name for an isolated demo. |
| `ENABLE_DEMO` | `true` | Allow the demo routes permitted by the environment. |
| `CORS_ALLOWED_ORIGINS` | `[]` | JSON list of exact HTTPS origins. Development uses the same-origin proxy. |
| `LOG_LEVEL` | `INFO` | Application logs also support WARNING and ERROR. |

Process environment variables take precedence over the root `.env` file, followed by defaults. Restart FastAPI after changing settings. Invalid environment names and blank profile or region values fail validation. Use `development` locally. The separate `production` configuration uses the AWS SDK credential chain and can read the cloud demo table. Never use it for workstation tests.

Keep credentials out of this repository. All frontend code and bundled configuration are public. The frontend needs no AWS settings. Vite forwards `/api/v1` and `/health` to the local API. Override `VITE_API_BASE_URL` in `frontend/.env.local` only for a trusted simulation API, including the `/api/v1` suffix. Restart Vite after changes. Never pass keys or raw credentials to Vite.

### 3. Start and populate DynamoDB Local

Run these commands at the repository root. Wait for the database container to start before running the CLI.

```powershell
$env:AWS_REGION = 'ap-southeast-2'
docker compose up -d dynamodb
docker compose ps
.\.venv\Scripts\python.exe -m backend.app.cli init
.\.venv\Scripts\python.exe -m backend.app.cli seed
```

Initialization checks the existing key and index layout. Repeating the seed command preserves edits and skips existing UUIDs. A new table receives 30 simulated Delhi shelters, 50 requests, 20 volunteers and 5 hand-authored recommendations. The named Docker volume survives `docker compose down`. Use `docker compose stop dynamodb` to pause it. The two health endpoints remain available without Docker.

**Upgrading from Phase 3** requires rerunning `init` on the existing table. It enables TTL on `expires_at` without reseeding. Recreate any previews that existed only in memory. New previews survive restarts and can be confirmed by another API worker using the same table and allocation settings.

The engine rejects observations older than 24 hours by default. If reusing older seed data, explicitly renew the simulated observation timestamps before previewing. This only touches the 30 known simulated shelter IDs. Their revisions change, invalidating outstanding proposals.

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli refresh-simulation
```

### Prepare a clean presentation

Use this instead of the regular seed and API startup when making a recording. Stop the previous API first. Run from the repository root in one PowerShell session with Docker Desktop ready.

```powershell
$env:AWS_REGION = 'ap-southeast-2'
$env:WARMGRID_ENV = 'development'
$env:AI_MODE = 'mock'
$env:WEATHER_MODE = 'live'
docker compose up -d dynamodb
$demo = .\.venv\Scripts\python.exe -m backend.app.cli reset-simulation | ConvertFrom-Json
if (-not $demo.table) { throw 'Could not prepare the demo' }
$env:DYNAMODB_TABLE = $demo.table
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --no-access-log
```

Start Vite in a second terminal as below. Refresh the browser after switching tables. The reset creates a new, randomly named DynamoDB Local simulation and prints its name as JSON. Keep the returned table name if you want to resume the same run in a different shell. Old tables, historical imports and user entries remain intact. No previous test history appears in the clean view. The command rejects production mode and non-loopback endpoints. It does not clean up old presentation tables.

A fixed January 2026 reference previously gave months-long waits. CLI seeding now uses one UTC reference and a separate seeded distribution of minutes. Aging continues between page loads. Existing rows keep their original timestamps. The five initial recommendations are illustrative examples. Their **Created** times describe the synthetic scenario. No beds have been reserved.

### 4. Start both applications

In terminal one, from the repository root, start FastAPI for the presentation. These overrides select the project region, synthetic AI fixtures and live weather. Use `WEATHER_MODE=off` to avoid external weather requests.

```powershell
$env:AWS_REGION = 'ap-southeast-2'
$env:AI_MODE = 'mock'
$env:WEATHER_MODE = 'live'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --reload-dir backend --host 127.0.0.1 --port 8000
```

In terminal two, start Vite.

```powershell
Set-Location frontend
npm.cmd run dev
```

Open [the dashboard](http://127.0.0.1:5173/). Check **API online** in the sidebar. Use Refresh to reload the data. Stop each server with Ctrl+C.

### Coordinator workspace

| Route | What to try |
| --- | --- |
| `/` | Check city totals, urgent groups, shelter occupancy and recent activity. |
| `/map` | Filter layers, zoom into clusters and open record details. OpenStreetMap tiles require network access. Markers and directory views work independently of tile requests. |
| `/report` | Choose Hinglish, Hindi or English. Check inferred fields, correct missing details, confirm coordinates, inspect the priority and confirm as a simulated reviewer. Unknown text needs manual input. |
| `/requests` | Search or filter, then open a detail drawer to review a pending group or manage a reservation. |
| `/shelters`, `/volunteers` | Inspect inventory and availability. Edit simulated free beds and status in a shelter drawer. Volunteers are read-only. |
| `/allocation` | Select reviewed groups and preview optimized or greedy recommendations, or compare both. Review proposed straight lines and reasons before approving. Cancel a reservation to release beds. |
| `/analytics` | Compare allocation benchmarks and review the saved Sydney Nova Micro evaluation by language. |
| `/demo` | Run isolated scenarios without changing the seeded inventory. |
| `/guide` | Read the original prototype and role descriptions. |

For a three-minute local walkthrough, start with **Compare Both** in Demo Lab. Follow the two groups and bed counts as the algorithms place whole families. Try the English fixture in **Multilingual report**, supply a missing count and approve a disposable preview. **Last bed** races two genuine transactions. **Stale proposal** closes a shelter between preview and approval and requests a fresh recommendation. Review the previous and replacement shelters and choose **Approve alternative**, then **Reset Simulation**. The last two use `POST /api/v1/demo/transactions/{scenario}` with `last-bed` or `stale` on DynamoDB Local. Finish in Analytics with the 1,000-request accessibility comparison.

To demonstrate recovery in the main workspace, select a reviewed request in Allocation Engine and generate a preview. In a second tab, close its shelter from Shelters, keeping the physical free count unchanged. Try to confirm the original preview. Inspect the amber comparison, select **Review alternative** and approve in the confirmation dialog. Reopen the original shelter and cancel the demo booking, or prepare a fresh table for the next recording.

The main report and allocation pages write to your local simulation. Demo Lab uses separate data. Use synthetic details and locations throughout.

### 5. Verify local integration

With both servers running, open another terminal at the repository root.

```powershell
.\scripts\smoke.ps1
```

This script checks the API directly, the same endpoint through Vite, and the HTML title. The expected response to `GET /health` is HTTP 200 with `{"status":"ok"}`. The response contains no configuration or credentials. To check manually, open [the direct endpoint](http://127.0.0.1:8000/health) and [the proxy endpoint](http://127.0.0.1:5173/health).

## Assisted reporting

The backend accepts English, Hindi and Hinglish reports. Use synthetic examples only. `AI_MODE=manual` and `WEATHER_MODE=off` are the defaults. Install the updated backend dependencies and restart the API. No database migration is needed from 3.1. The three built-in demonstrations always use isolated fixtures.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
Invoke-RestMethod "$api/demo/analyze-report" -Method Post -ContentType 'application/json' -Body '{"scenario":"A"}'
```

Try B for Hindi or C for a missing group size. See the [workflow and API examples](docs/ai-workflow.md) for corrections, approval, opt-in weather and Bedrock configuration. The [evaluation guide](docs/ai-evaluation.md) explains the 30 synthetic annotations, failure-inclusive metrics, paid request limits and resumable JSON checkpoints. **Priority scores are illustrative hackathon heuristics without medical validation.** The server creates a reviewed simulation request only after confirmation. Allocation preview and reservation approval remain separate.

Analytics uses the saved 7.3 pipeline run completed with the 7.3.1 timeout fix. Opening it requires no inference.

## Allocation engine and shared proposals

Preview stores only the proposed request and shelter IDs, their revisions, the proposal ID, strategy, timestamps and status. It leaves requests, allocations and bed counts unchanged. Previews expire after ten minutes by default. Confirmation checks the deadline even if DynamoDB still has the row. A missing, expired or stale proposal returns HTTP 409. The UI automatically rechecks one failed selection of up to 20 groups through the optimized engine. It can recommend the same site if the updated inventory remains eligible. No beds are held until a fresh explicit approval. A failed comparison, an expired replacement or a larger expired batch requires manual recomputation. See [replanning](docs/allocation-engine.md#conflict-aware-replanning).

Confirm up to 20 groups at a time. After a partial approval, specify the remaining request IDs explicitly. Preview again if their shelter revisions changed. Retry an interrupted confirmation with the original body and key, even after proposal cleanup. See [preview, review and release](docs/allocation-engine.md#preview-review-and-release) for details.

[Read the allocation guide](docs/allocation-engine.md) for the formulation, safety assumptions, approval and cancellation examples, and [measured comparisons](docs/allocation-engine.md#measured-benchmark). Compare both strategies without changing application data.

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark --demo
.\.venv\Scripts\python.exe -m scripts.benchmark
```

The demo places 2 of 6 people with greedy and 6 of 6 with CP-SAT. The full CLI compares 50, 100, 500 and 1,000 requests across seven synthetic scenarios. It writes JSON and CSV under `data/benchmarks/`. The benchmark endpoint accepts only loopback development or test requests with 2, 50 or 100 requests, one comparison at a time.

| Setting | Default | Meaning |
| --- | --- | --- |
| `MAX_DISTANCE_KM` | 50 | Maximum great-circle distance |
| `MAX_AGE_HOURS` | 24 | Maximum age of shelter observations |
| `PROPOSAL_TTL_SECONDS` | 600 | Simulation proposal lifetime |
| `SOLVER_TIMEOUT_SECONDS` | 5 | Shared CP-SAT time budget |
| `SOLVER_SEED` | 42 | Reproducible search seed |
| `SOLVER_DETERMINISTIC` | true | Force one solver worker |
| `SOLVER_WORKERS` | 1 | Worker count when deterministic mode is disabled |

## Local API

Open [Swagger UI](http://127.0.0.1:8000/docs) for input schemas and interactive requests. All paths below have prefix `/api/v1`. The original `/health` endpoint remains available.

| Path | Methods | Behavior and optional list filters |
| --- | --- | --- |
| `/shelters` | GET, POST | List by `status` or create a synthetic shelter |
| `/shelters/{id}` | GET, PATCH | Read or update inventory and accessibility |
| `/requests` | GET, POST | Filter by `status` and `priority` or create a pending request |
| `/requests/{id}` | GET | Retrieve a request |
| `/requests/{id}/status` | PATCH | Apply a validated lifecycle transition |
| `/volunteers` | GET, POST | Filter by `availability` or create a volunteer |
| `/volunteers/{id}` | PATCH | Update a volunteer and validate workload |
| `/allocations` | GET | Filter by `status`, `request_id`, `shelter_id`, `volunteer_id` |
| `/allocations/replan` | POST | Compare prior placements with current eligibility. Requires an Idempotency-Key. |
| `/demo/transactions/{scenario}` | POST | Isolated last-bed race or stale preview with manual replacement approval |
| `/allocations/preview` | POST | Generate a greedy or optimized plan and save expiring metadata |
| `/allocations/confirm` | POST | Approve up to 20 placements atomically |
| `/allocations/{id}/cancel` | POST | Restore an active reservation once |
| `/allocations/{id}` | GET | Retrieve one allocation |
| `/allocations/metrics` | GET | Active reservations and distance metrics |
| `/benchmarks/run` | POST | Isolated side-by-side demo or small local benchmark |
| `/ai/analyze-report` | POST | Analyze text or corrected facts |
| `/ai/confirm-report` | POST | Atomically save a reviewed request and retry receipt |
| `/weather` | GET | Weather for confirmed coordinates |
| `/priority/assess` | POST | Score structured facts |
| `/ai/status`, `/ai/metrics` | GET | Configuration and process counters |
| `/demo/analyze-report` | POST | Isolated scenarios A, B and C |
| `/dashboard/summary` | GET | Count requests, shelter places, volunteers and outstanding allocation recommendations |
| `/health` | GET | Process liveness |

Lists return `items` and `next_cursor`. Pass the UUID cursor back as `cursor` with identical filters. `limit` defaults to 25 and accepts 1–100. A null cursor ends the list. Creation of a shelter, request or volunteer returns 201. Allocation and benchmark operations return 200. A caller-supplied UUID gives duplicate protection. Reads and updates return 200. Errors use `error.code`, `error.message` and `error.fields` with 404, 409, 422 or 503.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
Invoke-RestMethod "$api/dashboard/summary"
Invoke-RestMethod "$api/shelters?status=OPEN&limit=5"
$body = @{ description='Simulated group'; latitude=28.61; longitude=77.2; people_count=2; priority='HIGH' }
$report = Invoke-RestMethod "$api/requests" -Method Post -ContentType 'application/json' -Body ($body | ConvertTo-Json)
Invoke-RestMethod "$api/requests/$($report.id)/status" -Method Patch -ContentType 'application/json' -Body '{"status":"REVIEWED"}'
```

The normal workflow is PENDING → REVIEWED → ALLOCATED → IN_PROGRESS → COMPLETED. REVIEWED can also move to UNALLOCATED and return for review. Use `required_accessibility` and `required_facilities` on new requests for mandatory constraints. Only reviewed groups are eligible. Preview does not hold capacity. Inspect the output before confirming with a simulated reviewer UUID, explicit approval and an `Idempotency-Key` header. Use the dedicated cancellation endpoint for active reservations. Completion releases the beds. Existing hand-authored recommendations still require explicit human approval on the status route and now reserve capacity through the same rules. No volunteer is selected automatically.

## Public occupancy snapshot

The optional importer reads the [DUSIB occupancy report](https://delhishelterboard.in/occupancy-report/) and writes `data/dusib.json`. Run it separately from seeding.

```powershell
.\.venv\Scripts\python.exe scripts/import_dusib.py
```

Use `--input path-to-report.html` to normalize a saved report offline. Do not commit raw HTML or generated datasets. The snapshot retains the publisher, URL, report and retrieval times, NS codes, locations, capacities and dated day/night observations. The importer excludes embedded contact tables. Missing measurements remain null. See [data provenance](data/README.md) for the verified snapshot. A historical headcount cannot establish current vacancies, so the importer never merges observations into the simulated shelter inventory.

## Automated checks

Run from the repository root. Neither server needs to be running.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest backend -q
Set-Location frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
Set-Location ..
```

Pytest uses Moto for isolated DynamoDB CRUD, indexing, pagination, concurrency and API checks. It also tests model validation, configuration, liveness and the offline DUSIB parser. Docker and network access are unnecessary for the default suite. With DynamoDB Local running, set `$env:WARMGRID_TEST_LOCAL = '1'` before Pytest to include concurrent approvals, cancellations, cleanup races and application restarts, then remove that environment variable. Vitest uses jsdom and mocked HTTP responses to test the role descriptions, navigation, and health indicator. The production build type-checks the app and writes static assets to `frontend/dist/`. Use `npm.cmd run test:watch` in `frontend/` for interactive frontend testing.

With DynamoDB Local running and Chrome installed, run `npm.cmd run test:browser` from `frontend/` on Windows. The launcher provisions a unique temporary table and starts the isolated API and Vite preview of the production build on ports 8016 and 5186 with mock AI and simulated weather. It removes its own table in a finally block. Browser tests refuse to mutate the presentation API. Screenshots and diagnostics stay under ignored `data/phase7/`. On other platforms run the root virtual environment's Python with `-m scripts.browser_tests` from the repository root.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `API unavailable` | Start Uvicorn on port 8000, check both health URLs, then refresh. Vite can display the page on its own. |
| Port already in use | Stop the conflicting local server. Vite uses a fixed port so the smoke check stays predictable. |
| Python import fails | Run from the repository root using the virtual environment executable and `--app-dir backend`. |
| npm cannot find the manifest | Run npm inside `frontend/`. The repository root has no `package.json`. Use `npm.cmd ci` with the existing lockfile. |
| npm 10 reports `edgesOut` while updating dependencies | The initial lockfile was generated with npm 11. Use npm 11 for dependency resolution if needed, then verify a clean `npm.cmd ci`. |

## Scope and next steps

See [architecture](docs/architecture.md) for the schema and approval boundaries. The [deployment plan](infrastructure/README.md) describes Python 3.12 x86-64 Lambda containers and Amazon ECR. Read [AGENTS.md](AGENTS.md) before contributing. Authenticated review and real-world assistance remain outside this demo. The Simulation button reports the configured AI mode, weather source, shelter provenance, API connectivity and local database environment.

</details>

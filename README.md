# WarmGrid AI

WarmGrid AI is a hackathon prototype for coordinating cold-wave assistance and shelter resources. The goal is to connect citizens who notice someone in need, volunteers who can respond, and NGO administrators who manage available space.

**Phase 2 is a local simulation.** The React landing page checks liveness. FastAPI supports shelter inventory, request review, volunteers, and simulated allocation recommendations in DynamoDB Local. There is no authentication, live dispatch, or booking. Never enter personal information. No AWS account or paid services are required.

## What runs today

| Component | Implementation | Local address |
| --- | --- | --- |
| Landing page | React, TypeScript, Vite, Tailwind CSS | [127.0.0.1:5173](http://127.0.0.1:5173/) |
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
│   ├── src/             Landing page, API status, styles and tests
│   └── vite.config.ts   React, Tailwind, API proxy and Vitest
├── infrastructure/      Reserved for future cloud work
├── scripts/             HTTP smoke check and DUSIB importer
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
| `AWS_REGION` | `us-east-1` | Region used by boto3. |
| `DYNAMODB_ENDPOINT_URL` | `http://127.0.0.1:8001` | HTTP loopback endpoint with an explicit port. |
| `DYNAMODB_TABLE` | `warmgrid-local` | Local table name. Use another name for an isolated demo. |

Process environment variables take precedence over the root `.env` file, followed by defaults. Restart FastAPI after changing settings. Invalid environment names and blank profile or region values fail validation. Setting `production` does not enable deployment or AWS calls.

Keep credentials out of this repository. All frontend code and bundled configuration are public. The frontend uses a relative `/health` URL and needs no AWS settings.

### 3. Start and populate DynamoDB Local

Run these commands at the repository root. Wait for the database container to start before running the CLI.

```powershell
docker compose up -d dynamodb
docker compose ps
.\.venv\Scripts\python.exe -m backend.app.cli init
.\.venv\Scripts\python.exe -m backend.app.cli seed
```

Initialization checks the existing key and index layout. Repeating the seed command preserves edits and skips existing UUIDs. A new table receives 30 simulated Delhi shelters, 50 requests, 20 volunteers and 5 hand-authored recommendations. The named Docker volume survives `docker compose down`. Use `docker compose stop dynamodb` to pause it. The two health endpoints remain available without Docker.

### 4. Start both applications

In terminal one, from the repository root, start FastAPI.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --reload-dir backend --host 127.0.0.1 --port 8000
```

In terminal two, start Vite.

```powershell
Set-Location frontend
npm.cmd run dev
```

Open [the landing page](http://127.0.0.1:5173/). The header should show **API online**. The page sends a liveness request when it loads. Refresh after restarting the API to check again. Stop each server with Ctrl+C.

### 5. Verify local integration

With both servers running, open another terminal at the repository root.

```powershell
.\scripts\smoke.ps1
```

This script checks the API directly, the same endpoint through Vite, and the HTML title. The expected response to `GET /health` is HTTP 200 with `{"status":"ok"}`. The response contains no configuration or credentials. To check manually, open [the direct endpoint](http://127.0.0.1:8000/health) and [the proxy endpoint](http://127.0.0.1:5173/health).

## Phase 2 API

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
| `/dashboard/summary` | GET | Count requests, shelter places, volunteers and outstanding proposals |
| `/health` | GET | Process liveness |

Lists return `items` and `next_cursor`. Pass the UUID cursor back as `cursor` with identical filters. `limit` defaults to 25 and accepts 1–100. A null cursor ends the list. POST returns 201. A caller-supplied UUID gives duplicate protection. Reads and updates return 200. Errors use `error.code`, `error.message` and `error.fields` with 404, 409, 422 or 503.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
Invoke-RestMethod "$api/dashboard/summary"
Invoke-RestMethod "$api/shelters?status=OPEN&limit=5"
$body = @{ description='Simulated group'; latitude=28.61; longitude=77.2; people_count=2; priority='HIGH' }
$report = Invoke-RestMethod "$api/requests" -Method Post -ContentType 'application/json' -Body ($body | ConvertTo-Json)
Invoke-RestMethod "$api/requests/$($report.id)/status" -Method Patch -ContentType 'application/json' -Body '{"status":"REVIEWED"}'
```

The normal workflow is PENDING → REVIEWED → ALLOCATED → IN_PROGRESS → COMPLETED. REVIEWED can also move to UNALLOCATED and return for review. Nonterminal requests can be cancelled. For a seeded recommendation, review its details first. An ALLOCATED update requires `{"status":"ALLOCATED","allocation_id":"<recommendation UUID>","human_approved":true}` on the matching reviewed request. This simulates an approval and writes an audit event. It cannot authenticate a reviewer, reserve beds or send help.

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
npm.cmd run build
Set-Location ..
```

Pytest uses Moto for isolated DynamoDB CRUD, indexing, pagination, concurrency and API checks. It also tests model validation, configuration, liveness and the offline DUSIB parser. Docker and network access are unnecessary for the unit suite. Vitest uses jsdom and mocked HTTP responses to test the role descriptions, navigation, and health indicator. The production build type-checks the app and writes static assets to `frontend/dist/`. Use `npm.cmd run test:watch` in `frontend/` for interactive frontend testing.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `API unavailable` | Start Uvicorn on port 8000, check both health URLs, then refresh. Vite can display the page on its own. |
| Port already in use | Stop the conflicting local server. Vite uses a fixed port so the smoke check stays predictable. |
| Python import fails | Run from the repository root using the virtual environment executable and `--app-dir backend`. |
| npm cannot find the manifest | Run npm inside `frontend/`. The repository root has no `package.json`. Use `npm.cmd ci` with the existing lockfile. |
| npm 10 reports `edgesOut` while updating dependencies | The initial lockfile was generated with npm 11. Use npm 11 for dependency resolution if needed, then verify a clean `npm.cmd ci`. |

## Scope and next steps

See [architecture](docs/architecture.md) for the local schema, approval boundaries, and deferred production design. Read [AGENTS.md](AGENTS.md) before contributing. Optimization, AI agents, maps, live weather, real reservations and AWS deployment are outside Phase 2.

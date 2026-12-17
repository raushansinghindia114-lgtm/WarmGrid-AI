# WarmGrid AI

WarmGrid AI is a hackathon prototype for coordinating cold-wave assistance and shelter resources. The goal is to connect citizens who notice someone in need, volunteers who can respond, and NGO administrators who manage available space.

**Phase 1 is local only.** The landing page describes planned roles and checks API liveness. It cannot accept reports, send help, or reserve shelter space. No AWS account, credentials, map service, weather feed, or AI model is needed.

## What runs today

| Component | Implementation | Local address |
| --- | --- | --- |
| Landing page | React, TypeScript, Vite, Tailwind CSS | [127.0.0.1:5173](http://127.0.0.1:5173/) |
| Health endpoint | Python 3.12, FastAPI, Pydantic, Uvicorn | [127.0.0.1:8000/health](http://127.0.0.1:8000/health) |
| Interactive API docs | FastAPI OpenAPI UI | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) |
| Tests | Pytest and HTTPX, Vitest and Testing Library | Run locally with the commands below |

## Repository layout

```
.
├── backend/
│   ├── app/             FastAPI entry point and environment settings
│   ├── tests/           Liveness and configuration tests
│   └── requirements*.txt
├── frontend/
│   ├── public/          Local logo and winter illustration
│   ├── src/             Landing page, API status, styles and tests
│   └── vite.config.ts   React, Tailwind, API proxy and Vitest
├── infrastructure/      Reserved for future cloud work
├── scripts/             Local HTTP smoke check
├── data/                Data handling rules, no records
├── docs/architecture.md Current design and future boundaries
├── AGENTS.md            Contribution rules and phase limits
└── .env.example         Safe local configuration defaults
```

## Local setup

Use Python **3.12**, Node.js **22.12 or newer in the 22.x line**, and npm. The initial build was verified on Windows with Python 3.12.10, Node.js 22.15.1, and npm 10.9.2. Use two terminals, each initially opened at the repository root. PowerShell examples use `npm.cmd` so they also work where PowerShell blocks the npm script shim.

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
| `AWS_PROFILE` | `warmgrid` | Local profile name reserved for future integrations. |
| `AWS_REGION` | `us-east-1` | Region reserved for future integrations. |

Process environment variables take precedence over the root `.env` file, followed by defaults. Restart FastAPI after changing settings. Invalid environment names and blank profile or region values fail validation. Setting `production` does not enable deployment or AWS calls.

Keep credentials out of this repository. All frontend code and bundled configuration are public. The frontend uses a relative `/health` URL and needs no AWS settings.

### 3. Start both applications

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

### 4. Verify local integration

With both servers running, open another terminal at the repository root.

```powershell
.\scripts\smoke.ps1
```

This script checks the API directly, the same endpoint through Vite, and the HTML title. The expected response to `GET /health` is HTTP 200 with `{"status":"ok"}`. The response contains no configuration or credentials. To check manually, open [the direct endpoint](http://127.0.0.1:8000/health) and [the proxy endpoint](http://127.0.0.1:5173/health).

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

Pytest exercises the ASGI app in process, including configuration validation and precedence. Vitest uses jsdom and mocked HTTP responses to test the role descriptions, navigation, and health indicator. The production build type-checks the app and writes static assets to `frontend/dist/`. Use `npm.cmd run test:watch` in `frontend/` for interactive frontend testing.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `API unavailable` | Start Uvicorn on port 8000, check both health URLs, then refresh. Vite can display the page on its own. |
| Port already in use | Stop the conflicting local server. Vite uses a fixed port so the smoke check stays predictable. |
| Python import fails | Run from the repository root using the virtual environment executable and `--app-dir backend`. |
| npm cannot find the manifest | Run npm inside `frontend/`. The repository root has no `package.json`. Use `npm.cmd ci` with the existing lockfile. |
| npm 10 reports `edgesOut` while updating dependencies | The initial lockfile was generated with npm 11. Use npm 11 for dependency resolution if needed, then verify a clean `npm.cmd ci`. |

## Scope and next steps

See [architecture](docs/architecture.md) for the proposed boundaries around Leaflet, Open-Meteo, DynamoDB, OR-Tools, Amazon Bedrock, LangGraph, and AWS hosting. These components are intentionally deferred. The project requires deterministic planning, explicit human approval for assignments, concurrency-safe reservations, idempotent writes, and clear separation of simulated and live information.

Read [AGENTS.md](AGENTS.md) before contributing. Phase 2 requires a separate request.

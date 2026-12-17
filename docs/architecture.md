# WarmGrid AI architecture

## Phase 2 local runtime

The React page still renders without the backend. FastAPI additionally exposes versioned simulation endpoints backed by DynamoDB Local. Only the separate report importer contacts DUSIB. No cloud resources are required.

```mermaid
flowchart LR
    Browser[Browser] -->|GET /| Vite[Vite on 127.0.0.1 port 5173]
    Browser -->|GET /health| Vite
    Vite -->|Proxy /health| API[FastAPI on 127.0.0.1 port 8000]
    Env[Environment and optional root .env] --> Settings[Pydantic settings]
    Settings --> API
    Client[API client or Swagger UI] -->|/api/v1| API
    API --> Services[Validation and lifecycle services]
    Services --> Repo[Typed repositories]
    Repo -->|boto3| DB[(DynamoDB Local port 8001)]
    DUSIB[Public occupancy report] --> Import[Optional importer]
    Import --> Snapshot[Local JSON snapshot]
```

### Request path

1. Vite serves the React application, bundled font, and local SVG artwork. Tailwind builds styles with the Vite plugin.
2. When the page mounts, `ApiStatus` requests `/health` from the current origin. Vite forwards that path to Uvicorn. A same-origin request avoids a broad CORS policy.
3. FastAPI serializes a typed `HealthResponse`. A successful request returns HTTP 200 and `{"status":"ok"}`. It makes no external calls. This signal describes process liveness only.
4. The indicator shows **API online** for a successful response with the expected status. An unexpected response, network failure, or five-second timeout shows **API unavailable**. Reloading the page starts a new check. The indicator says nothing about shelter availability or an active response service.

### Configuration boundary

`backend/app/config.py` resolves the optional root `.env` from the module path. Pydantic validates settings when FastAPI starts. Process variables override file values, and omitted fields use defaults. The app keeps the settings on its state. They do not appear in the health response or browser bundle.

| Setting | Local default | Use |
| --- | --- | --- |
| `WARMGRID_ENV` | `development` | Validated environment label, also accepts `test` and `production` |
| `AWS_PROFILE` | `warmgrid` | Local SDK profile or an empty in-memory profile of that name |
| `AWS_REGION` | `us-east-1` | Region selected for boto3 |
| `DYNAMODB_ENDPOINT_URL` | `http://127.0.0.1:8001` | Only loopback HTTP endpoints are accepted |
| `DYNAMODB_TABLE` | `warmgrid-local` | Table shared by the five entity types |

Loading FastAPI creates no tables or clients. The data routes use a request-scoped boto3 resource with bounded timeouts, no proxy, an explicit local endpoint and randomly generated local signing values. Configured AWS credentials are never used to sign emulator requests. The Docker image is pinned by digest. Its shared local database uses a named volume and a loopback-only port.

## Local data model

The CLI verifies or creates a single table. Every record uses string keys `kind` and `id`. The latter is a canonical UUID. `payload` is the model's JSON representation including the source label. This preserves timestamps and numeric values through Pydantic without relying on boto3 float serialization. The private `revision` is a fresh UUID after every write.

| Partition key `kind` | Sort key | `by_state` index partition `bucket` |
| --- | --- | --- |
| Shelter | Shelter UUID | `Shelter#OPEN`, `Shelter#FULL`, or `Shelter#CLOSED` |
| AssistanceRequest | Request UUID | `AssistanceRequest#<status>` |
| Volunteer | Volunteer UUID | `Volunteer#True` or `Volunteer#False` |
| Allocation | Recommendation UUID | `Allocation#<status>` |
| AuditEvent | Event UUID | Omitted from the index |

The global secondary index sorts by `id` and projects all fields. Base reads use strong consistency. Indexed results may lag recent writes. Queries resume after the previous page's final UUID, and the repository reads one extra matching item to determine whether a cursor is needed. It filters priority and recommendation references while traversing paginated results. Keep filters unchanged between pages. The sort order is UUID order, independent of creation time.

The dashboard aggregates paginated base queries for the small demo inventory. Total capacity includes closed shelters. Available capacity includes only open shelters. Volunteer availability in the summary also requires spare workload. Recommendations count only unapproved proposals. These reads do not form an atomic snapshot. The small number of partition keys, application-side secondary filters and full inventory aggregation need a scale review before production.

## Request lifecycle and consistency

| From | Permitted next states |
| --- | --- |
| PENDING | REVIEWED, CANCELLED |
| REVIEWED | ALLOCATED, UNALLOCATED, CANCELLED |
| UNALLOCATED | REVIEWED, CANCELLED |
| ALLOCATED | IN_PROGRESS, CANCELLED |
| IN_PROGRESS | COMPLETED, CANCELLED |
| COMPLETED, CANCELLED | None |

New requests always start pending. A status update cannot directly supply assignment IDs. Moving to ALLOCATED requires explicit human approval of a matching RECOMMENDED record. The service checks group size against current open capacity and checks the volunteer's availability and assignment limit. One conditional transaction writes the request, its audit event and the approved recommendation, and checks both inventory revisions. Other transitions atomically update the request and append an audit event. Illegal or stale transitions produce a conflict. Cancelled records retain previous identifiers for history.

The approval flag is a simulated acknowledgement. There is no authentication, capacity hold, workload change, dispatch or optimization. Only hand-authored demo recommendations exist. Approval does not prevent two different requests from referring to the same places. No real-world use is supported.

Creates require an absent key. Retrying a POST with the same UUID returns 409. PATCH merges permitted changes, validates the resulting record, and compares the revision read by that operation before writing. It detects races during the read/write cycle. Client-side stale edits submitted later still need a future version precondition. Duplicate seeding skips existing keys. A zero-availability open shelter becomes full, and adding places to a full shelter reopens it unless explicitly closed.

## API and trust boundaries

`routes.py` defines the HTTP contracts, `services.py` handles state and summaries, and `repository.py` owns DynamoDB reads and writes. The [API reference](../README.md#phase-2-api) lists all methods. HTTP errors have a stable code, message and field list. SDK failures produce a sanitized 503. Structured application logs include method, route template, latency and status. Use `--no-access-log` on Uvicorn to suppress its independent raw URL log.

The [report importer](../scripts/import_dusib.py) preserves historical observations from the [DUSIB report](https://delhishelterboard.in/occupancy-report/). It reads only the public location link in each shelter row. It validates date and shift headers, records missing values as null and replaces the ignored JSON output only after parsing succeeds. See [data provenance](../data/README.md). Simulation records never receive official labels.

### Verification

- Pytest uses HTTPX's ASGI transport to exercise the health contract without a socket. Settings tests isolate environment variables and use a credential-free test file. Moto tests cover persistence, conflicts, pagination, approval checks and dashboard aggregation. The importer uses offline HTML fixtures in tests.
- Vitest and Testing Library render the page in jsdom with controlled responses. Tests cover the prototype notice, roles, navigation, API success, invalid responses, and network failure.
- `scripts/smoke.ps1` verifies both HTTP paths and the Vite entry page against running processes. See [local setup](../README.md#local-setup).

## Proposed architecture for later phases

The remaining design concerns authenticated, operational use. The simulation and local database above are the current implementation.

### Responsibility and access

| Role | Intended capabilities | Boundary |
| --- | --- | --- |
| Citizen | Report someone who may need assistance | No access to other people's reports or shelter administrative records |
| Volunteer | View authorized assignments and update progress | Access limited to the necessary details for the assigned task |
| NGO administrator | Maintain shelter availability, review proposals, approve or decline assignments | Access scoped to the organization and authorized resources |

Before accepting reports, design authentication, enforce permissions at the API, and define consent, retention, and deletion practices. A selected role in the browser must never determine access on its own.

### Service boundaries

| Component | Proposed responsibility | Failure behavior to design for |
| --- | --- | --- |
| React and Leaflet | Show authorized reports and shelter context | Provide a list view and avoid leaking precise coordinates to map providers |
| FastAPI and Pydantic | Validate requests, check permissions, coordinate use cases | Reject invalid input and unauthorized changes before invoking services |
| Open-Meteo adapter | Supply time-stamped weather context | Show missing or stale weather explicitly and preserve the last observation time |
| Google OR-Tools | Generate feasible proposals using approved constraints and objectives | Return an explicit unresolved outcome when no valid plan exists |
| Amazon Bedrock and LangGraph | Assist with redacted report summaries and explanations | Keep structured data and the review workflow usable when assistance fails |
| Amazon DynamoDB | Store authorized state and support conditional writes | Reject stale updates and prevent capacity from being consumed twice |

Add modules when a real use case needs them. Keep HTTP validation, domain decisions, and I/O separate. Make time, data versions, and policy inputs explicit so a proposal can be reproduced independently of a web request.

### Allocation and human approval

A future proposal should use a fixed input snapshot with versioned constraints, stable ordering, an explicit objective, and deterministic tie-breaking. Record solver settings and policy versions. Test repeated runs, equal-cost solutions, insufficient space, and infeasible inputs. A model must never set allocation priorities, select recipients, approve assignments, or commit capacity.

Present the proposed action, applicable constraints, unmet needs, and data freshness to an authorized reviewer. Require a deliberate approval tied to the proposal version before assigning real assistance. Record the reviewer, decision, and time. If capacity or request state changes before approval, return the proposal for review.

### Concurrency and retries

Before enabling reservations, require these properties.

- **Capacity invariant.** The number of confirmed places plus active holds cannot exceed usable capacity. Check current capacity and expected versions when writing.
- **Atomic updates.** Couple reservation state, capacity changes, and the recorded operation outcome in one transaction where required. A failed condition must leave no partial assignment.
- **Idempotency.** Scope a caller's operation key to the actor and action. A matching retry returns the prior outcome. Reusing a key for different input must fail.
- **Expiry and cancellation.** Release capacity exactly once. Test concurrent approval, cancellation, expiration, and retries after a lost response.

A useful acceptance test is two concurrent approvals for one remaining bed. At most one can succeed, and replaying the winner must leave capacity unchanged.

### Data provenance and privacy

Phase 2 contains simulated workflow records and a separately imported historical snapshot. Keep **SIMULATED** labels visible in any future workflow UI. Keep source, collection time, and freshness attached to live observations. Never silently replace missing live information with simulated values.

Collect the minimum necessary data. Exclude names, exact locations, free-text reports, access tokens, and contact details from general logs. Design redaction and review before sending any data to an AI provider.

### Future AWS deployment

The planned deployment places static assets on **AWS Amplify** and exposes the API through **API Gateway** and **Lambda**. Decide how the hosted frontend routes API calls before deployment because Vite's development proxy is local. Use scoped execution roles for workloads. Keep `warmgrid` as a configurable local profile only.

Plan **CloudWatch** metrics for latency, errors, conditional-write conflicts, and retries, with redacted logs and defined retention. Review regional service availability, solver packaging, authorization, cost limits, and rollback procedures before provisioning. Cloud deployment requires a separate request.

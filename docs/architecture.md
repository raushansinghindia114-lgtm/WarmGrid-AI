# WarmGrid AI architecture

## Phase 7 local runtime

The React dashboard opens on the simulation. The shell, guide and recorded analytics remain usable during an API outage. FastAPI additionally exposes versioned simulation endpoints backed by DynamoDB Local. Only the separate report importer contacts DUSIB. No cloud resources are required.

```mermaid
flowchart LR
    Browser[Browser] -->|GET /| Vite[Vite on 127.0.0.1 port 5173]
    Browser -->|Requests under /api/v1 and /health| Vite
    Browser -->|Visible map tiles| OSM[OpenStreetMap]
    Vite -->|Same-origin proxy| API[FastAPI on 127.0.0.1 port 8000]
    Env[Environment and optional root .env] --> Settings[Pydantic settings]
    Settings --> API
    Client[API client or Swagger UI] -->|/api/v1| API
    API --> Services[Validation and lifecycle services]
    API --> Reporting[Stateless LangGraph workflow]
    Reporting -->|Opt-in text extraction| Nova[Bedrock Converse]
    Reporting -->|Confirmed coordinates only| Forecast[Open-Meteo or simulation]
    Reporting --> Rules[Deterministic advisory score]
    API --> Review[Explicit simulated human approval]
    Review --> Repo
    Services --> Engine[Read-only eligibility and allocation engine]
    Engine --> Greedy[Priority-aware nearest shelter]
    Engine --> Solver[OR-Tools CP-SAT]
    Services --> Repo[Typed repositories]
    Repo -->|boto3| DB[(DynamoDB Local port 8001)]
    DUSIB[Public occupancy report] --> Import[Optional importer]
    Import --> Snapshot[Local JSON snapshot]
```

### Request path

1. Vite serves the React application, bundled font, and local SVG artwork. Tailwind builds styles with the Vite plugin.
2. React Router selects a lazy page inside the coordinator shell. The typed client uses the Vite proxy or a public `VITE_API_BASE_URL`. No frontend AWS SDK or provider secret is needed.
3. TanStack Query checks health every 30 seconds and refreshes the city every minute. The city query loads the dashboard summary and follows every cursor for the four directories. It rejects repeated cursors. A failed refresh displays a retry message. The last successful timestamp tracks the city query. Liveness alone gives no guarantee of inventory freshness.
4. Dashboard counts exclude completed and cancelled groups from the active queue. Urgent means active high or critical priority. All shelter beds contribute to occupancy, while only open beds contribute to availability. A location estimate uses the nearest listed shelter as a landmark. Map clusters, labels and straight-line proposals use the same coordinates. OpenStreetMap sees tile requests for the visible area. Use synthetic locations only.
5. The header requests city weather at a fixed Delhi point every ten minutes. Incident weather uses confirmed coordinates through the backend. Only mock mode enables raw text analysis in the UI. Manual input sends structured facts. Corrections, explicit citizen confirmation and separate reviewer approval precede creation. The request API omits detailed audit metadata, so the reporting workflow displays the explanation before approval.
6. A synchronous lock rejects duplicate clicks. The report keeps one key during the form lifetime. Approval and cancellation keep a retry key with the matching identifiers in tab session storage. Requests, reports and precise coordinates are never persisted in browser storage by this client. A successful mutation invalidates city data. Expiry and HTTP 409 block approval until review of a new preview. Server revisions and conditional transactions remain authoritative.

### Isolated demonstrations and measurements

Demo Lab calls the bounded benchmark and synthetic multilingual endpoints only on interaction. The new transaction endpoint checks loopback and non-production mode, limits work to one run per process, creates a private random DynamoDB Local table and deletes it after the race. The stale scenario keeps a single pending tabletop exercise per server process until reset, a new run or expiry. Approval targets the exact replacement ID and reuses a stable simulated reviewer and receipt for retries. No client may specify a table. Restarting this local worker loses the exercise and can leave its temporary table behind. The last-bed case synchronizes independent stores immediately before commit. The stale case changes a shelter revision, tries approval and generates a separate preview. Neither path retries a reservation automatically.

Analytics bundles the measured rows from [results.json](benchmarks/results.json), the structured counterpart of [results.csv](benchmarks/results.csv). Workload and scenario selectors pair strategies by key. People counts, rates, latency, distance, violations and solver outcomes come from the recorded runs. Timings are single observations. No benchmark or inference runs on page load. Failed provider calls and mock results cannot establish live model accuracy.

### Configuration boundary

`backend/app/config.py` resolves the optional root `.env` from the module path. Pydantic validates settings when FastAPI starts. Process variables override file values, and omitted fields use defaults. The app keeps the settings on its state. They do not appear in the health response or browser bundle.

| Setting | Local default | Use |
| --- | --- | --- |
| `WARMGRID_ENV` | `development` | Validated environment label, also accepts `test` and `production` |
| `AWS_PROFILE` | `warmgrid` | Local SDK profile or an empty in-memory profile of that name |
| `AWS_REGION` | `ap-southeast-2` | Project region selected for boto3 |
| `DYNAMODB_ENDPOINT_URL` | `http://127.0.0.1:8001` | Loopback in development. Test containers also accept `http://dynamodb:8000`. Omit in production. |
| `DYNAMODB_TABLE` | `warmgrid-local` | Table shared by domain records, proposals and retry receipts |
| `PROPOSAL_TTL_SECONDS` | `600` | Preview lifetime in seconds, from 1 to 3,600 |

Loading FastAPI creates no tables or clients. The local data routes use a request-scoped boto3 resource with bounded timeouts, no proxy, an explicit local endpoint and randomly generated local signing values. Configured AWS credentials are never used to sign emulator requests. The Compose database image is pinned by digest. Its shared local database uses a named volume and a loopback-only port.

## Local data model

The CLI verifies or creates a single table. Every record uses string keys `kind` and `id`. Domain IDs are canonical UUIDs. For domain records and receipts, `payload` is the model's JSON representation including the source label. This preserves timestamps and numeric values through Pydantic without relying on boto3 float serialization. The private `revision` is a fresh UUID after every write.

| Partition key `kind` | Sort key | `by_state` index partition `bucket` |
| --- | --- | --- |
| Shelter | Shelter UUID | `Shelter#OPEN`, `Shelter#FULL`, or `Shelter#CLOSED` |
| AssistanceRequest | Request UUID | `AssistanceRequest#<status>` |
| Volunteer | Volunteer UUID | `Volunteer#True` or `Volunteer#False` |
| Allocation | Recommendation UUID | `Allocation#<status>` |
| AuditEvent | Event UUID | Omitted from the index |
| Receipt | UUID derived from simulated reviewer and key | Omitted from the index |
| Replan | SHA-256 of comparison retry key | No index. Short-lived replay response and input fingerprint |
| ReportReceipt | UUID derived from simulated reviewer and report retry key | Omitted from the index |
| Proposal | Proposal UUID | Omitted from the index |

Proposal rows have their own compact format. The sort key `id` holds the API's `proposal_id`. Other attributes are `strategy`, UTC `created_at`, numeric `expires_at`, `status` and `pairs`. Each entry in the JSON string `pairs` contains only request and shelter UUIDs and their two observed revision UUIDs. No location, description, capacity, solver output or reviewer identity is copied. The repository bounds proposals at 1,000 assignments and the encoded field at 320 KiB, leaving space for the fixed fields and names within the [DynamoDB item size limit](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Constraints.html).

The initialization CLI enables [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html) on `expires_at` in Unix seconds. It refuses a conflicting TTL policy. Proposals and comparison receipts carry this attribute. Deletion is asynchronous, so the application rejects expired proposals on read and checks the deadline again when constructing the transaction. Proposal expiry never releases beds or removes a reservation receipt.

The global secondary index sorts by `id` and projects all fields. Base reads use strong consistency. Indexed results may lag recent writes. Queries resume after the previous page's final UUID, and the repository reads one extra matching item to determine whether a cursor is needed. It filters priority and recommendation references while traversing paginated results. Keep filters unchanged between pages. The sort order is UUID order, independent of creation time.

**Capacity accounting.** Each shelter stores physical capacity and physical free beds. Its occupied count is total minus free and already includes the reserved subset. Available means physical free at an OPEN site. Unavailable means free at a closed site. A full site has zero free. The summary guarantees total = occupied including reserved + available + unavailable. A closed site can have both occupied and unavailable beds. Cancelling while closed credits physical free beds but leaves them unavailable. Freshness and mandatory group needs are further eligibility checks. Recorded solver utilization measures the fraction of initially open beds used by that plan, independently of physical occupancy.

The old summary excluded 26 free beds at closed Shahdara and 31 at closed Dwarka while the chart subtracted all free beds from total. The missing category was unavailable capacity. Counts now come from the API summary, and directory rows, charts and map popups show the distinction.

The dashboard aggregates paginated base queries for the small demo inventory. Total capacity includes closed shelters. Available capacity includes only open shelters. Volunteer availability in the summary also requires spare workload. Recommendations count only RECOMMENDED allocations. Preview metadata stays outside dashboard counts. These reads do not form an atomic snapshot. The small number of partition keys, application-side secondary filters and full inventory aggregation need a scale review before production.

## Request lifecycle and consistency

| From | Permitted next states |
| --- | --- |
| PENDING | REVIEWED, CANCELLED |
| REVIEWED | ALLOCATED, UNALLOCATED, CANCELLED |
| UNALLOCATED | REVIEWED, CANCELLED |
| ALLOCATED | IN_PROGRESS, CANCELLED |
| IN_PROGRESS | COMPLETED, CANCELLED |
| COMPLETED, CANCELLED | None |

New requests always start pending. A status update cannot directly supply assignment IDs. Only reviewed groups participate in planning. Legacy hand-authored recommendations still require a matching request, an available volunteer and an explicit approval. Their approval now performs a conditional bed reservation. New plans support a shelter reservation without volunteer selection.

## Reporting boundary

The [reporting package](../backend/app/reporting/) accepts bounded text or a complete set of corrections. LangGraph runs without a checkpointer. The client retains the report UUID and supplies corrected facts. Only transient weather caching, rate counters and aggregate diagnostics use worker memory. The [workflow guide](ai-workflow.md) documents the conditions and provider restrictions.

Approval uses a separate route. The local reviewer identity is server-defined. A stable request UUID derived from the report ID protects against a second approval under a new key. The service validates the ordinary PENDING → REVIEWED transition, then writes the reviewed request, status audit and ReportReceipt together with absent-key conditions. The receipt stores a fingerprint and original outcome identifiers, so replay needs neither a new weather lookup nor a model call. Failed writes leave no partially created request. Keep idempotency keys distinct for different reports. Report IDs correlate submissions and confer no privileges.

Neither the graph nor the model can approve assignments. The existing allocation service sees only the resulting reviewed record. Demonstrations call the pure planning function with synthetic inputs and have no repository access.

## Allocation boundary

See [the allocation guide](allocation-engine.md) for objective ordering, the baseline, transaction semantics and measured comparisons.

- `eligibility.py` validates mandatory features, geography, group size and observation age at preview and confirmation. A group's explicit requirements determine eligibility.
- `engine.py` builds one eligible graph and compares the priority-aware nearest baseline with CP-SAT. No solver or benchmark can write application data. `scenarios.py` supplies the isolated synthetic inputs.
- `proposals.py` returns the plan and saves a PENDING proposal through `proposal_repository.py`. This is the only write during preview. Any worker sharing the table can read it consistently, including after restart. Clients can select proposed requests. They cannot override placements, quantities or distances.
- Confirmation conditionally replaces the proposal in the reservation transaction. The condition matches its status, original remaining pairs and deadline, and requires that deadline to exceed the application check time. Removing the selected pairs changes the status to PARTIALLY_CONFIRMED or CONFIRMED. Comparing the pairs protects even disjoint concurrent approvals with the same starting status. A removed proposal cannot be recreated by the transaction.
- `reservations.py` rereads the authoritative data and commits the entire selected batch, capped at 20 groups. Each request and shelter revision must still match. Inventory tracks both free and reserved beds. A receipt, allocations and audit entries are created in the same transaction. A failed precondition leaves all selected records untouched. The reviewer-scoped receipt is checked before reading the proposal, so an identical successful retry works after TTL cleanup.
- Cancellation and completion release the recorded bed count once. Active reservations cannot be cancelled through a generic status update. A lost HTTP response is recoverable by replaying the original idempotency key and body. No authentication, live dispatch or volunteer routing is implemented.

Creates require an absent key. Retrying a POST with the same UUID returns 409. PATCH merges permitted changes, validates the resulting record, and compares the revision read by that operation before writing. It detects races during the read/write cycle. Client-side stale edits submitted later still need a future version precondition. Duplicate seeding skips existing keys. A zero-availability open shelter becomes full, and adding places to a full shelter reopens it unless explicitly closed.

## API and trust boundaries

`routes.py` defines the HTTP contracts. `services.py` handles state and summaries. `repository.py` and `proposal_repository.py` own DynamoDB reads and writes. The [API reference](../README.md#local-api) lists all methods. HTTP errors have a stable code, message and field list. SDK failures produce a sanitized 503. Structured application logs include method, route template, latency and status. Use `--no-access-log` on Uvicorn to suppress its independent raw URL log.

The [report importer](../scripts/import_dusib.py) preserves historical observations from the [DUSIB report](https://delhishelterboard.in/occupancy-report/). It reads only the public location link in each shelter row. It validates date and shift headers, records missing values as null and replaces the ignored JSON output only after parsing succeeds. See [data provenance](../data/README.md). Simulation records never receive official labels.

### Verification

- Pytest uses HTTPX's ASGI transport to exercise the health contract without a socket. Settings tests isolate environment variables and use a credential-free test file. Moto tests cover persistence, conflicts, pagination, approval checks and dashboard aggregation. The importer uses offline HTML fixtures in tests.
- Vitest and Testing Library render the page in jsdom with controlled responses. Tests cover the prototype notice, roles, navigation, API success, invalid responses, and network failure.
- Playwright drives the local review, reservation and cancellation journey, compares inventory before and after, exercises isolated scenarios and checks responsive navigation. The suite covers an intercepted HTTP 409 and a real shelter edit after preview. It verifies that the alternative remains unreserved until approval. The test server uses a fresh loopback table. See [clean simulation setup](../README.md#prepare-a-clean-presentation).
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
| Amazon Bedrock and LangGraph | Coordinate extraction and human review of synthetic reports | Keep structured data and the review workflow usable when assistance fails |
| Amazon DynamoDB | Store authorized state and support conditional writes | Reject stale updates and prevent capacity from being consumed twice |

Add modules when a real use case needs them. Keep HTTP validation, domain decisions, and I/O separate. Make time, data versions, and policy inputs explicit so a proposal can be reproduced independently of a web request.

### Allocation and human approval

The current planner uses a versioned input snapshot with configured constraints, stable ordering, an explicit objective, and deterministic tie-breaking. Record solver settings and policy versions. Test repeated runs, equal-cost solutions, insufficient space, and infeasible inputs. A model must never set allocation priorities, select recipients, approve assignments, or commit capacity.

Present the proposed action, applicable constraints, unmet needs, and data freshness to an authorized reviewer. Require a deliberate approval tied to the proposal version before assigning real assistance. Record the reviewer, decision, and time. If capacity or request state changes before approval, return the proposal for review.

### Concurrency and retries

Maintain these guarantees when moving beyond simulation. Only previews expire in this phase. There are no temporary bed holds.

- **Capacity invariant.** The number of confirmed places plus active holds cannot exceed usable capacity. Check current capacity and expected versions when writing.
- **Atomic updates.** Couple reservation state, capacity changes, and the recorded operation outcome in one transaction where required. A failed condition must leave no partial assignment.
- **Idempotency.** Scope a caller's operation key to the actor and action. A matching retry returns the prior outcome. Reusing a key for different input must fail.
- **Expiry and cancellation.** Release capacity exactly once. Test concurrent approval, cancellation, expiration, and retries after a lost response.

The DynamoDB Local suite synchronizes competing writes for one remaining bed, duplicate approvals, disjoint subsets, identical retries and concurrent releases. It tests cleanup during confirmation and runs preview, approval and replay in separate Python processes. The default Pytest suite uses Moto for isolation.

### Data provenance and privacy

The local workspace contains simulated workflow records and a separately imported historical snapshot. Keep **SIMULATED** labels visible in any future workflow UI. Keep source, collection time, and freshness attached to live observations. Never silently replace missing live information with simulated values.

Collect the minimum necessary data. Exclude names, exact locations, free-text reports, access tokens, and contact details from general logs. Design redaction and review before sending any data to an AI provider.

### Deployment prerequisites

Keep simulation, demo and browser-test routes isolated. Add authenticated reviewer identity and authorization, validate routing and region restrictions, verify provider access separately, and agree retention, rate limits, observability and map tile capacity before serving real traffic. Pending replacement recommendations still require fresh human approval. See [conflict recovery](allocation-engine.md#conflict-aware-replanning).

### Phase 8 public demonstration in ap-southeast-2

[Open WarmGrid AI](https://main.d272owyxhor855.amplifyapp.com) · [Backend health](https://nylf2nup8e.execute-api.ap-southeast-2.amazonaws.com/api/v1/health)

The public report route opens the fixed synthetic examples. The allocation page uses stored greedy and optimized benchmarks. The local interface retains editable records and transaction controls. The API independently rejects privileged operations. The operator import uses the stack creation timestamp to reproduce synthetic data and conditional inserts to preserve existing rows.

Amplify Hosting serves static assets. The compiled HTTPS API URL points to an API Gateway HTTP API with payload version 2.0. Mangum adapts events to FastAPI in a Python 3.12 x86-64 Lambda image from private ECR. The solver and LangGraph load on demand. CloudWatch receives structured method, route template, status and elapsed time for handled requests. Body, query and exception messages stay out of application logs.

Production startup validates Sydney, explicit HTTPS origins, a dedicated `warmgrid-public-*` synthetic table, no emulator endpoint or workstation profile in the process, and no live providers. Data access uses execution-role credentials. CloudFormation owns schema creation. No init, reset or seed runs at startup. The runtime role may query the demo table and its index, read items and write logs. An authorized operator must separately review and populate only synthetic rows.

Public mode disables OpenAPI. Without a session the shared inventory remains read-only, with a fixed isolated reporting example. With demos enabled and a valid visitor header, the API permits simulated reporting, review, inventory edits, planning, confirmation, replanning and release. Benchmark execution and the separate race exercises stay local.

Each browser generates a random bearer identifier with a start time and retains it in local storage. The server rejects expired sessions after two hours independently of DynamoDB TTL. Treat this identifier as private. It does not establish a real identity. A deterministic synthetic baseline is generated at the session start time. Changes, proposals, receipts and audits go to hashed `Sim#` partitions without shared index entries. The first change requires an absent key and subsequent changes require matching revisions. The same DynamoDB transaction commits approval and inventory changes. Reset discards browser access, and old data expires asynchronously. CORS is not authentication. Never enter real information.

See [deployment](deployment.md) for cloud limits and [testing](testing.md) for local evidence. Real dispatch, paid public inference and shared inventory writes require separate authorization and design.

### Bedrock extraction boundary

The interactive workflow screens text for unsafe instructions, competing quantities and clearly unrelated requests before inference. The additive `semantic_outcome` describes the text decision. The existing `next_action` still accounts for mandatory map confirmation and human review. The isolated benchmark checks source semantics after validating the response envelope. Only scoring code reads the separate expected outcomes. Analytics includes a reviewed numeric snapshot from Phase 7.3 (resumed with 7.3.1) and reports new semantic metrics only for runs that recorded those decisions.

Converse uses a forced record_facts tool as a structured response format only. It cannot execute actions. Nova proposes language and verbatim group, need and landmark spans. The server matches NFC-normalized quotes with collapsed whitespace and returns the original source spans. Only group and needs quotes allow ASCII case differences. Numbers, punctuation and negation remain significant. Deterministic rules inspect the complete source for contradicting counts, subgroup relationships and explicit needs. A discarded optional need receives a diagnostic and cannot supply a fact. Missing totals or locations trigger clarification. Unsafe or unsupported critical inputs require manual entry. Unrecognized phrases can leave fields unknown or require manual completion. Counts inferred from parents require review. Schema, evidence and count checks run before the workflow computes missing information. See [verification](ai-evaluation.md). Public status reflects successful HTTP extractions in this worker only. CLI calls do not update it.

The offline scoring code and explicitly authorized live evaluator use the same extraction validator. Persisted benchmark checkpoints contain per-report scoring counts and sanitized diagnostics. Individual failures earn no correctness credit. Interactive submission permits one call. An opt-in evaluator correction shares the transient retry budget. Only a validation field and static reason are added to the system message. No annotation, previous model output or arbitrary error text goes into that message. A local lock and pre-dispatch checkpoints prevent overlapping runs and automatic replay of uncertain calls. Analytics can include an explicitly exported numeric summary from a reviewed complete run. It has no direct access to the evaluator or its checkpoints.

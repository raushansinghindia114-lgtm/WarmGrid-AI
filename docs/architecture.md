# WarmGrid AI architecture

## Phase 1 runtime

The two local processes verify a single integration path. The browser can display the project overview even if FastAPI is unavailable. The API has no persistence, background workers, outbound requests, or AWS clients.

```mermaid
flowchart LR
    Browser[Browser] -->|GET /| Vite[Vite on 127.0.0.1 port 5173]
    Browser -->|GET /health| Vite
    Vite -->|Proxy /health| API[FastAPI on 127.0.0.1 port 8000]
    Env[Environment and optional root .env] --> Settings[Pydantic settings]
    Settings --> API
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
| `AWS_PROFILE` | `warmgrid` | Future local SDK configuration |
| `AWS_REGION` | `us-east-1` | Future regional configuration |

The variables only describe configuration. Startup does not look up credentials, validate a profile against AWS, or create resources.

### Verification

- Pytest uses HTTPX's ASGI transport to exercise the health contract without a socket. Settings tests isolate environment variables and use a credential-free test file.
- Vitest and Testing Library render the page in jsdom with controlled responses. Tests cover the prototype notice, roles, navigation, API success, invalid responses, and network failure.
- `scripts/smoke.ps1` verifies both HTTP paths and the Vite entry page against running processes. See [local setup](../README.md#local-setup).

## Proposed architecture for later phases

Everything below is a design constraint or proposal. No workflows, integrations, tables, agents, or infrastructure have been implemented.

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

Phase 1 contains no operational records. The illustration is decorative. Future demonstrations should use synthetic fixtures with visible **SIMULATED** labels and isolated storage. Keep source, collection time, and freshness attached to live observations. Never silently replace missing live information with simulated values.

Collect the minimum necessary data. Exclude names, exact locations, free-text reports, access tokens, and contact details from general logs. Design redaction and review before sending any data to an AI provider.

### Future AWS deployment

The planned deployment places static assets on **AWS Amplify** and exposes the API through **API Gateway** and **Lambda**. Decide how the hosted frontend routes API calls before deployment because Vite's development proxy is local. Use scoped execution roles for workloads. Keep `warmgrid` as a configurable local profile only.

Plan **CloudWatch** metrics for latency, errors, conditional-write conflicts, and retries, with redacted logs and defined retention. Review regional service availability, solver packaging, authorization, cost limits, and rollback procedures before provisioning. Cloud deployment requires a separate request.

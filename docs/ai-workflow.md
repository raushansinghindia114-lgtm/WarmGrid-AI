# Assisted incident reporting

**Local simulation only.** Use synthetic text, coarse synthetic coordinates and fictional approval reasons. The rules are illustrative AWS Winter Hacks 2026 heuristics without medical validation. Never rely on this application for emergency triage, dispatch or denial of help.

## Run a demonstration

Start the services from the [README](../README.md#local-setup). A, B and C always use isolated fixtures, regardless of provider settings. They never call AWS or Open-Meteo. They need no database. Only the final, explicitly approved example runs the existing pure CP-SAT planner against a synthetic shelter. It produces no confirmable proposal or reservation.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
$json = 'application/json'
Invoke-RestMethod "$api/demo/analyze-report" -Method Post -ContentType $json -Body '{"scenario":"A"}'
Invoke-RestMethod "$api/demo/analyze-report" -Method Post -ContentType $json -Body '{"scenario":"B"}'
Invoke-RestMethod "$api/demo/analyze-report" -Method Post -ContentType $json -Body '{"scenario":"C"}'
```

| Scenario | Synthetic result | Clarification |
| --- | --- | --- |
| A · Hinglish | Delhi railway station, two children, blankets and shelter needed. Two parents and the four-person total are marked inferred. | Confirm counts and coordinates. |
| B · Hindi | कश्मीरी गेट, two elderly people outdoors requesting shelter | Confirm coordinates. |
| C · English | Family near the bus station seeking shelter | Confirm count and coordinates. |

After reviewing C, simulate confirmation with a count of three and inspect the isolated plan.

```powershell
$point = @{ latitude=28.6; longitude=77.2; confirmed=$true }
$demo = @{ scenario='C'; people_count=3; coordinates=$point; citizen_confirmed=$true; human_approved=$true }
Invoke-RestMethod "$api/demo/analyze-report" -Method Post -ContentType $json -Body ($demo | ConvertTo-Json -Depth 5)
```

## API workflow

Each [LangGraph invocation](../backend/app/reporting/workflow.py) has typed state, no checkpointer, no external tracing and a recursion limit of 12. There is no system of agents sharing a session. The client keeps the report UUID and resubmits complete corrected facts to any worker. Analysis performs no database writes.

1. `validate_input` accepts either text of 1–1,500 characters or structured facts. Suspected instruction injection or contact information routes to manual entry. Structured corrections skip inference.
2. `extract_report` makes at most one logical Converse call, matches an exact mock fixture or signals manual entry. `validate_extraction` checks bounded counts, separate adult, child and elderly groups, controlled needs labels, original text excerpts and the location. Model-generated coordinates, diagnoses, priorities, extra fields and tool calls are rejected. Only fields listed in `inferred_fields` are marked derived. Review the evidence even for other fields. Quote checks cannot prove a statement is supported.
3. `identify_missing_information` builds questions for unknown group size, landmark and unconfirmed coordinates. A failed extraction ends in `prepare_human_review` with a fallback reason, empty facts, null priority and manual entry. Otherwise missing details skip weather and allow provisional scoring. Never fill an unknown count with zero.
4. `fetch_weather` runs for complete facts with confirmed coordinates. `assess_priority` and `generate_explanation` run deterministically. `prepare_human_review` returns the steps, provider, latency, token counts when available, evidence, missing fields, questions, weather and suggestion. `simulation_mode` always describes the simulated assistance workflow. Inspect `provider` and `weather.mode` separately.
5. A separate local approval endpoint rechecks the submitted facts and recomputes the suggestion. Corrections and overrides are explicit. The model has no tools, database access or path to approval.

### Correct and review a synthetic report

Set `AI_MODE=mock` before starting FastAPI to use the example text. Manual mode returns the editable fallback. The following requests use the normal local table. The last step writes a simulated reviewed request. Keep the same UUID and retry key across retries.

```powershell
$inputReport = @{ text='Delhi railway station ke paas ek family hai, 2 bachche aur unke parents hain. Unke paas blankets nahi hain.' }
$draft = Invoke-RestMethod "$api/ai/analyze-report" -Method Post -ContentType $json -Body ($inputReport | ConvertTo-Json)
$draft.extraction
$facts = @{ people_count=4; adults_count=2; children_count=2; location_text='Delhi railway station'; required_facilities=@('blankets'); vulnerability_factors=@('children','no_blankets') }
$inputFacts = @{ facts=$facts; coordinates=$point }
$corrected = $inputFacts + @{ report_id=$draft.report_id }
$advice = Invoke-RestMethod "$api/ai/analyze-report" -Method Post -ContentType $json -Body ($corrected | ConvertTo-Json -Depth 5)
$advice.priority_explanation
Invoke-RestMethod "$api/priority/assess" -Method Post -ContentType $json -Body ($inputFacts | ConvertTo-Json -Depth 5)
Invoke-RestMethod "$api/weather?latitude=28.6&longitude=77.2&confirmed=true"
Invoke-RestMethod "$api/ai/status"
Invoke-RestMethod "$api/ai/metrics"
```

Only proceed after the simulated citizen and reviewer have checked the corrected details. To change the suggested priority, also include a nonempty `override_reason` of at most 180 characters. Supply only the fields of `Facts`, excluding evidence and workflow metadata. Recheck mandatory facilities and accessibility labels against inventory. These are strict allocation constraints.

```powershell
$review = $corrected + @{ priority=$advice.suggested_priority; citizen_confirmed=$true; human_approved=$true }
$headers = @{ 'Idempotency-Key'=[guid]::NewGuid().ToString() }
$created = Invoke-RestMethod "$api/ai/confirm-report" -Method Post -Headers $headers -ContentType $json -Body ($review | ConvertTo-Json -Depth 5)
$selection = @{ request_ids=@($created.request_id) }
Invoke-RestMethod "$api/allocations/preview" -Method Post -ContentType $json -Body ($selection | ConvertTo-Json)
```

The server assigns `simulation-local-reviewer`. Only loopback development and test clients can approve. This is a demonstration of consent and review. There is no authenticated identity or proof that two different people reviewed the submission. Never expose these ports to untrusted users. Report IDs and agreement flags provide no authorization. The [atomic approval](architecture.md#reporting-boundary) stores minimal request fields, an audit with the override reason, and a receipt. It excludes the source report, quotes and location text. Retry a lost response with the same body and key. A repeated key with different data or a different key for the same approved report returns 409. Invalid data or a missing override reason returns 422. If the suggestion changed, review again.

## Configuration and safeguards

- `AI_MODE=manual` is the default. `mock` matches the three exact fixtures and the shorter Hinglish example above. Other text falls back to manual entry. Live inference never substitutes a mock result.
- `AI_MODE=live` requires an explicitly authorized local test, a private `BEDROCK_API_SECRET` of at least 32 characters and the matching `X-Bedrock-Key` header. Never put it in browser code. Requests without permission return 403. The per-process rolling limit defaults to three text submissions per minute (`BEDROCK_CALLS_PER_MINUTE`), then 429. Production disables paid HTTP inference. Metrics are aggregate counters per worker since startup, including cumulative measured latency and reported tokens. Status performs no paid probe.
- `BEDROCK_MODEL_ID` accepts a model or inference profile ID. The legacy [Nova Micro US profile](https://docs.aws.amazon.com/nova/latest/userguide/what-is-nova.html) `us.amazon.nova-micro-v1:0` remains unverified for `AWS_REGION=ap-southeast-2`. Use mock mode until a compatible model and permitted routing are verified. Use `AWS_PROFILE=warmgrid` locally. Lambda will use execution-role credentials. The [Converse API](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html) uses a separate system instruction, JSON-quoted data, zero temperature, 768 maximum output tokens, 3-second connection and 15-second read timeouts, and at most two SDK attempts. Permission, throttle, timeout, model incompatibility and invalid output errors use sanitized codes. See [evaluation](ai-evaluation.md) for permissions and verification.
- `WEATHER_MODE=off` is the default. `simulated` generates labeled synthetic conditions. `live` sends rounded coordinates (two decimal places) and weather parameters to the [Open-Meteo forecast API](https://open-meteo.com/en/docs). No report description or identity is included. Times are UTC. Current model time, age, °C temperature and apparent temperature, relative humidity in percent, km/h wind, mm precipitation and the next six hourly temperatures and minimum are returned. This is modeled weather. Check provider attribution and usage terms before deployment.
- Weather uses two attempts at most with 2-second connect and 4-second read timeouts. Each worker caches up to 128 rounded points for `WEATHER_CACHE_SECONDS=300` (zero disables caching). Forecast rollover, malformed units, missing hours, future or old observations (`WEATHER_MAX_AGE_SECONDS=3600`) prevent use of stale data. Weather failure leaves the other factors available.
- Use Uvicorn with `--no-access-log`. Avoid query-string logging, SDK debug logs, external tracing and model invocation logging of payloads. Pattern filters cannot reliably identify every injection or personal detail. Only submit synthetic examples.

## Priority rules

[Configuration](../backend/app/reporting/priority_rules.json) version demo-1 adds two points each for children, elderly people, accessibility needs, reported cold or outdoor exposure, and no shelter or a shelter request. It adds one each for missing blankets, missing warm clothing and waiting at least 60 minutes. Current, apparent or six-hour minimum temperature at or below 8 °C adds two points once. Each factor counts once. Missing weather contributes no deduction. Scores below 4 suggest MEDIUM, 4–6 HIGH and 7 or above CRITICAL. Reviewers can choose any existing priority with a reason. No score triggers denial, dispatch, automatic allocation or reservation.

Before real use, implement authenticated review, shared quotas, data retention controls, tests for language bias and privacy, and independent safety review. Package the JSON rules with the [planned Lambda image](../infrastructure/README.md). Retest Python 3.12 Linux x86-64 wheels, cold starts, memory and timeout budgets for the new dependencies. No deployment is part of Phase 4.

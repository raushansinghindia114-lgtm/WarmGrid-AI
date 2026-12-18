# Intelligent shelter allocation

**SIMULATED · Phase 6.** This local service helps a reviewer compare shelter placements. It cannot dispatch volunteers, verify a real reviewer or accept sensitive records. A suggestion holds no inventory. Only a successful reservation transaction changes availability.

## Inputs and eligibility

[Eligibility](../backend/app/eligibility.py) is shared by preview and confirmation. A group has a positive size, priority, creation time and two explicit lists of mandatory features, `required_accessibility` and `required_facilities`. Vulnerability descriptions never imply an unstated requirement. Only REVIEWED requests can be assigned. A confirmed request is excluded even if a separate data source incorrectly reports it as reviewed.

A candidate must be OPEN with enough available beds for everyone. Each required feature must match a known shelter label after case folding. There is no fuzzy matching. Missing, unknown and empty lists do not satisfy mandatory needs. The default maximum inventory observation age is 24 hours. Future observations also fail. An old request can remain eligible. Reservation writes preserve the underlying observation time.

Distance is a great-circle approximation on a sphere of radius 6,371.0088 km. With angles in radians,

```text
a = sin²(Δlatitude / 2) + cos(latitude1) cos(latitude2) sin²(Δlongitude / 2)
d = 2 R asin(sqrt(min(1, a)))
```

It measures geographical proximity only. It cannot estimate road distance, travel time, or accessibility of a route. Coordinates are checked before a bounded 32,768-entry cache lookup. A preview computes one candidate graph shared by greedy and CP-SAT. The configured 50 km limit uses the unrounded distance.

Malformed input at the HTTP boundary produces 422. Within the engine, unplaced groups receive reason codes drawn from `INSUFFICIENT_CAPACITY`, `SHELTER_CLOSED`, `ACCESSIBILITY_UNAVAILABLE`, `MISSING_FACILITIES`, `DISTANCE_EXCEEDED`, `ALREADY_ALLOCATED`, `INVALID_REQUEST_STATUS`, `MISSING_LOCATION`, `STALE_DATA` and `NO_SHELTERS`. The list aggregates causes across shelters. `CAPACITY_COMPETITION` indicates that an individually valid candidate lost out in the joint plan.

## Formulation

For request i let nᵢ be people, uᵢ indicate HIGH or CRITICAL priority and wᵢ be the dense rank of creation time, newest first starting at one. Older requests have larger ranks. Equal timestamps have equal ranks. For shelter j let cⱼ be currently available beds, already reduced by reservations. For each eligible pair let dᵢⱼ be the geographical distance rounded to integer metres.

```text
x[i,j] = 1 if group i goes to shelter j, 0 otherwise
y[i]   = 1 if group i is unassigned, 0 otherwise
sum_j x[i,j] + y[i] = 1                         for each request i
sum_i n[i] x[i,j] <= c[j]                       for each shelter j
```

Only eligible pairs have variables. One binary choice covers the entire group. The [optimizer](../backend/app/engine.py) maximizes this ordered tuple lexicographically.

```text
( sum u[i] x[i,j],
  sum n[i] x[i,j],
 -sum n[i] d[i,j] x[i,j],
  sum w[i] x[i,j] )
```

An additional urgent **request** takes precedence over additional people. The second objective favors headcount. The third minimizes person-metres. The last prefers older groups when earlier terms tie. Waiting rank is ordinal and does not measure severity. Both urgent categories count equally for CP-SAT. These are demonstration policy decisions, pending review before operational use.

### Greedy baseline

```text
Copy available capacities
For each request ordered by CRITICAL, HIGH, MEDIUM, LOW, then oldest, then UUID
    Filter eligible shelters to those with enough remaining capacity
    Select minimum (unrounded distance, shelter UUID)
    If none qualify, record a rejection
    Otherwise assign the whole group and subtract its size locally
```

### Optimization and fallback

The baseline supplies a complete feasible hint. CP-SAT optimizes one integer objective at a time. Only a proven optimum becomes an equality for the following solve. The four stages share a wall-clock budget, default five seconds, starting before model construction. A partial solution can leave beds unused, especially during urgent-only optimization. The engine fills remaining feasible groups in baseline order without moving incumbents. It compares the full objective tuple against the best valid solution seen so far, including greedy. Equal scores prefer the lexicographically smaller sorted list of request and shelter indices in stable input order.

A timeout without an incumbent retains greedy. A later timeout keeps the best feasible result, including the baseline if it won. `fallback_used` identifies a retained baseline on an unproven run. `optimality_proven` requires all four stages to return OPTIMAL. The solver uses seed 42 and a single worker in deterministic mode. Turning off `SOLVER_DETERMINISTIC` enables `SOLVER_WORKERS`. Sorted inputs, a fixed seed and one worker stabilize reproducible examples. Wall-time cutoffs can still change the incumbent on a busy machine. IDs, timestamps and timings also vary.

With R requests, S shelters and E eligible pairs, sorting costs O(R log R + S log S). Checking bounded feature lists costs O(RS). Greedy then costs O(R + E) and the graph occupies O(R + S + E) space. The model has E + R binary variables. The capacitated indivisible assignment problem can require exponential search. Solver time excludes eligibility, I/O and response formatting. Preview bounds are 1,000 requests, 1,000 shelters and 60,000 input pairs. Filter by request IDs for a smaller plan.

## Preview, review and release

1. [Preview](../backend/app/proposals.py) reads versioned base records and active approvals. With no filter it selects reviewed requests. Explicit IDs also allow inspection of rejection reasons. The [shared repository](../backend/app/proposal_repository.py) creates one PENDING row with a random proposal UUID, request and shelter IDs and revisions, strategy, creation time and expiry. It caps the pairs at 1,000 and 320 KiB encoded. A larger preview fails with 422. Inventory, requests and allocations remain untouched. All workers using the same table can confirm the result after restart.
2. [Confirmation](../backend/app/reservations.py) accepts the proposal ID, simulated reviewer UUID, strict approval flag and optionally up to 20 proposed request IDs. The server rejects extra fields, rereads current data, checks revisions and re-evaluates the requirements, status, distance and capacity. The client cannot override assignments. Unselected groups stay unchanged. After a partial approval, explicitly select outstanding requests. Omitting the selection would change the meaning of approving the whole preview, so the server rejects it with 409.
3. A single DynamoDB transaction covers the **whole selected batch**. It writes one updated request, one new APPROVED allocation and one audit event per group, one consolidated write per affected shelter, one idempotency receipt and a conditional proposal update. At most 82 writes occur for 20 groups. A conflict rejects the whole batch with 409. Re-preview after any change affecting a selected request or shelter.
4. Request and shelter revisions must still match. The proposal must retain its status, remaining pairs and unexpired deadline. The transaction removes just the approved pairs and marks the proposal PARTIALLY_CONFIRMED or CONFIRMED. An unselected request sharing a changed shelter needs a new preview. Every new key must be absent. A request revision prevents duplicate active assignments. A shelter revision protects the capacity check and decrement together. Inventory edits must keep available plus reserved beds within total capacity. There are no provisional bed holds or automatic releases on proposal expiry.
5. Cancellation checks the active allocation, request linkage and exact reserved count before restoring beds, marking both records CANCELLED and auditing the change. Completion from IN_PROGRESS also releases the bed count exactly once. Closed shelters remain closed. Direct request cancellation of a reserved group is rejected. Legacy recommendation approval via status PATCH requires an existing matching recommendation, explicit approval and available volunteer, then runs the same eligibility and bed accounting transaction. Historical Phase 2 approvals without a recorded reservation cannot credit beds.
6. The `Idempotency-Key` header is scoped to the simulated reviewer. The stored fingerprint covers operation, target and validated body. A successful retry returns the original response, even after cancellation or expiry. Different input with the same key returns 409. A new key cannot repeat an already-applied confirmation or cancellation. On a 503 or lost response, retry the identical body and key. Failed operations do not write success receipts.

The default lifetime is ten minutes. The server checks the UTC deadline on a strongly consistent read and again just before submitting the transaction. Missing and expired proposals return 409 even when TTL deletion is delayed. That last time check uses the application clock, so workers need synchronized clocks. Receipt replay takes precedence over expiry. See the [storage layout](architecture.md#local-data-model).

The approval flag records a simulated decision. It provides no identity verification. Protect reviewer identity and access and decide receipt retention before distributed use. Current reads for metrics and active approvals traverse local datasets. They are not consistent snapshots across partitions. Only the conditional write establishes the reservation.

## Conflict-aware replanning

After a failed confirmation for changed resources, exhausted capacity, ineligibility or a competing reservation, the UI makes one comparison attempt for the rejected selection. The selected preview also triggers one attempt on expiry. Replanning is event-driven while the view is open. It never moves a confirmed group or automatically commits. No background worker watches inventory.

`POST /api/v1/allocations/replan` requires an `Idempotency-Key` and an object with `previous_proposal_id` and `previous`, a list of 1–20 distinct placements containing `request_id`, `shelter_id` and `distance_km`. The original distance is client display history because proposal storage deliberately omits it. Existing snapshot pairs must match. After TTL deletion historical labels are unverified and used only for comparison. All solver inputs come from versioned base reads. The service reuses eligibility, CP-SAT and greedy fallback without changing objectives. A failed atomic batch is evaluated together, including any members still eligible at their original site.

The response includes affected IDs, the original and replacement IDs, reasons, distances, current availability, the new plan and a human approval flag. Latency measures the lookup and calculation before publication. If no group fits, the replacement ID is null and no confirmable snapshot is stored. Requests stay in their current states for review. A short-lived retry receipt publishes atomically with the new proposal, replaying the same result for identical requests. It expires one hour after the comparison proposal. Different inputs with the same key conflict. Concurrent callers can compute independently but only one result is published for that key.

The comparison can become stale immediately. A request sequence guard and pending controls prevent late display updates. Review the comparison and approve the replacement separately via the normal confirmation endpoint. Replacements never trigger another automatic expiry cycle. A new explicit approval can encounter its own conflict. For a failed comparison, an expired replacement, an already consumed selection or an expired batch above 20, refresh and recompute manually. Reviewer identity and key scoping need authentication before deployment.

## Reproduce locally

Follow the [startup instructions](../README.md#local-setup). The isolated scenario and benchmarks require only the virtual environment.

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark --demo
.\.venv\Scripts\python.exe -m scripts.benchmark
```

The demo uses equal priorities. The older two-person group is closest to A, which has four beds. B has two. The four-person family fits only at A. Greedy serves 2 of 6. Optimized places the first group at B and the family at A, serving 6 of 6. The result includes both plans, routes expressed as straight-line distances, unplaced reasons, remaining capacities and timing. Neither command opens a database connection.

### HTTP examples

With the local API running, preview first. The following PowerShell commands use a synthetic reviewer and generated retry keys. Inspect the proposed groups before running approval.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
$json = 'application/json'
$demo = Invoke-RestMethod "$api/benchmarks/run" -Method Post -ContentType $json -Body '{}'
$plan = Invoke-RestMethod "$api/allocations/preview" -Method Post -ContentType $json -Body '{"strategy":"optimized"}'
$plan.assignments
$plan.unallocated_requests
```

Choose the first proposed group for this simulation. If no group qualifies, check freshness, capacity and request status. Switching `strategy` to `greedy` uses the same eligibility checks.

```powershell
$review = @{ reviewer_id = [guid]::NewGuid().ToString(); human_approved = $true }
$body = $review + @{ proposal_id = $plan.proposal_id; request_ids = @($plan.assignments[0].request_id) }
$headers = @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
$result = Invoke-RestMethod "$api/allocations/confirm" -Method Post -Headers $headers -ContentType $json -Body ($body | ConvertTo-Json)
$id = $result.allocations[0].id
Invoke-RestMethod "$api/allocations/$id"
Invoke-RestMethod "$api/allocations/metrics"
$cancelHeaders = @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
Invoke-RestMethod "$api/allocations/$id/cancel" -Method Post -Headers $cancelHeaders -ContentType $json -Body ($review | ConvertTo-Json)
```

### Tests

The standard suite uses offline fixtures and Moto. To exercise synchronized writes, start DynamoDB Local and run the following in PowerShell. The integration tests use temporary local tables and independent boto3 sessions. A barrier synchronizes competing writes for the last bed, the same request, the same proposal, identical retries, disjoint subsets and cancellation. Separate tests remove a proposal just before commit and run preview, approval and retry in fresh application processes. Tests remove their tables on exit.

```powershell
$env:WARMGRID_TEST_LOCAL = '1'
.\.venv\Scripts\python.exe -m pytest backend -q
Remove-Item Env:WARMGRID_TEST_LOCAL
```

## Measured benchmark

[JSON including configuration](benchmarks/results.json) and [CSV](benchmarks/results.csv) contain 56 simulated runs. Reproduce with `python -m scripts.benchmark`. Fresh outputs go to `data/benchmarks/`, outside Git. The reference machine used Windows 11 build 26300, AMD Ryzen 5 4600H, 12 logical CPUs, Python 3.12.10 and OR-Tools 9.15.6755. Seed 42, one worker, two seconds shared across solver stages, 20 km cutoff, one timed run per strategy and workload. Both strategies see the same in-memory records with cold distance caches. Timings include candidate construction, plans and explanations, excluding process startup, data generation, HTTP and DynamoDB. They can exceed two seconds.

Normal demand uses 12 shelters with total capacity about 110% of headcount. High demand and limited capacity use about 65% and 35%. Accessibility requires step-free access for half of requests at one third of shelters. Large families have 5–10 members. Uneven demand clusters requests near the center. Adversarial cases repeat the two-shelter demo with independent service requirements, using as many shelters as requests. Their larger candidate matrices explain the extra preprocessing time.

G means greedy and O means optimized strategy, including fallback where marked. People counts are headcounts. Urgent percentages measure requests and are undefined when none are urgent. Allocation rate uses people. Average distance is per assigned group. Person-distance uses unrounded km times people. Utilization is the fraction of initially open available beds filled by the plan.

| Scenario | Requests | People | G served | O served | G urgent % | O urgent % | G ms | O ms | Solver | Fallback |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| normal | 50 | 145 | 140 | 145 | 100.0 | 100.0 | 3.9 | 318.2 | OPTIMAL | no |
| high_demand | 50 | 145 | 91 | 96 | 100.0 | 100.0 | 3.7 | 654.1 | OPTIMAL | no |
| limited_capacity | 50 | 145 | 47 | 48 | 70.0 | 70.0 | 4.6 | 157.1 | OPTIMAL | no |
| accessibility | 50 | 145 | 124 | 133 | 100.0 | 100.0 | 5.2 | 360.3 | OPTIMAL | no |
| large_families | 50 | 374 | 356 | 374 | 100.0 | 100.0 | 6.1 | 375.2 | OPTIMAL | no |
| uneven | 50 | 145 | 129 | 141 | 100.0 | 100.0 | 4.9 | 1142.5 | OPTIMAL | no |
| adversarial | 50 | 150 | 50 | 150 | — | — | 15.9 | 43.9 | OPTIMAL | no |
| normal | 100 | 296 | 292 | 296 | 100.0 | 100.0 | 13.0 | 1225.0 | OPTIMAL | no |
| high_demand | 100 | 296 | 191 | 192 | 100.0 | 100.0 | 10.3 | 1583.5 | OPTIMAL | no |
| limited_capacity | 100 | 296 | 108 | 108 | 88.1 | 92.9 | 17.7 | 1490.4 | OPTIMAL | no |
| accessibility | 100 | 296 | 249 | 274 | 92.9 | 100.0 | 10.1 | 791.3 | OPTIMAL | no |
| large_families | 100 | 731 | 686 | 731 | 100.0 | 100.0 | 10.9 | 2014.0 | FEASIBLE | no |
| uneven | 100 | 296 | 296 | 296 | 100.0 | 100.0 | 9.2 | 1940.5 | OPTIMAL | no |
| adversarial | 100 | 300 | 100 | 300 | — | — | 59.5 | 119.8 | OPTIMAL | no |
| normal | 500 | 1520 | 1520 | 1520 | 100.0 | 100.0 | 45.4 | 2127.5 | FEASIBLE | yes |
| high_demand | 500 | 1520 | 984 | 984 | 100.0 | 100.0 | 57.2 | 2074.1 | FEASIBLE | yes |
| limited_capacity | 500 | 1520 | 528 | 528 | 68.3 | 79.4 | 49.6 | 2070.1 | FEASIBLE | no |
| accessibility | 500 | 1520 | 1224 | 1316 | 98.9 | 100.0 | 51.1 | 2069.7 | FEASIBLE | no |
| large_families | 500 | 3760 | 3500 | 3500 | 100.0 | 100.0 | 51.4 | 2071.2 | FEASIBLE | yes |
| uneven | 500 | 1520 | 1477 | 1515 | 100.0 | 100.0 | 49.6 | 2078.9 | FEASIBLE | no |
| adversarial | 500 | 1500 | 500 | 1500 | — | — | 1752.2 | 2004.1 | OPTIMAL | no |
| normal | 1000 | 3030 | 3010 | 3010 | 100.0 | 100.0 | 102.2 | 2145.0 | FEASIBLE | yes |
| high_demand | 1000 | 3030 | 1968 | 1968 | 100.0 | 100.0 | 94.8 | 2190.9 | FEASIBLE | yes |
| limited_capacity | 1000 | 3030 | 1056 | 1056 | 70.3 | 70.5 | 97.6 | 2154.2 | FEASIBLE | no |
| accessibility | 1000 | 3030 | 2420 | 2597 | 99.6 | 99.8 | 111.6 | 2228.0 | FEASIBLE | no |
| large_families | 1000 | 7509 | 7341 | 7341 | 100.0 | 100.0 | 100.9 | 2152.5 | FEASIBLE | yes |
| uneven | 1000 | 3030 | 3030 | 3030 | 100.0 | 100.0 | 112.6 | 2271.7 | FEASIBLE | yes |
| adversarial | 1000 | 3000 | 1000 | 3000 | — | — | 7397.0 | 8357.9 | OPTIMAL | no |

All runs had zero capacity violations. Of 28 optimized comparisons, 15 proved optimality, 13 were feasible without proof and 7 of the latter retained greedy. At 1,000 accessibility-constrained requests the optimizer served 177 more people. In several large workloads it did not improve headcount. Greedy was faster throughout. A single synthetic run does not predict operational latency or prove general superiority.

## Lambda compatibility

A local x86-64 [AWS Lambda Python 3.12 image](https://docs.aws.amazon.com/lambda/latest/dg/python-image.html) on Amazon Linux 2023 loaded the Linux wheels and solved the six-person example. Installing OR-Tools alone reported an SDK dateutil conflict. Installing the entire backend dependency set together in an isolated target passed `pip check` and occupied **294 MiB**. The [Lambda package limits](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html) allow 250 MB uncompressed across a zip and layers. Follow the [Lambda and ECR plan](../infrastructure/README.md) for a later deployment, pin the complete dependency set, recheck architecture, solver memory and cold starts, and test time limits under actual compute constraints. The Windows virtual environment cannot be deployed. ARM64, Lambda invocation and production scaling remain unverified. No cloud resources were created.

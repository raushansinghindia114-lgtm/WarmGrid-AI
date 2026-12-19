# Multilingual extraction evaluation

[The corpus](../data/synthetic_reports.jsonl) contains 30 synthetic reports with fixed annotations. There are ten each in English, Devanagari Hindi and Roman-script Hinglish. Cases include missing counts and locations, inconsistent totals, family groups, elderly people, accessibility needs, unrelated input and attempted instruction injection. Each row records expected facts and a separate list of mandatory missing fields. Omitted facts mean unknown. None of the texts provides confirmed coordinates. Adult and elderly counts are disjoint. The family example treats two parents as an inference requiring review.

**No live Bedrock scores or usage measurements are included.** The automated suite uses mocked model responses and known metric examples. Passing tests establish workflow behavior only. Built-in demo fixtures overlap the evaluation set and must never be counted as model predictions.

## Access and paid verification

From the repository root use the Python 3.12 environment in the [README](../README.md). The project uses `warmgrid` and `ap-southeast-2`. Keep `AI_MODE=mock` during the demo. Use the regional model ID amazon.nova-micro-v1:0 for Nova Micro. Only use the following commands after selecting a compatible model and, where applicable, a permitted inference profile. If the local session has expired, first renew it using the profile's sign-in method. These optional read-only checks query AWS without requesting generation.

```powershell
aws bedrock get-foundation-model-availability --model-id amazon.nova-micro-v1:0 --profile warmgrid --region ap-southeast-2
```

This check needs `bedrock:GetFoundationModelAvailability`. Check [model compatibility](https://docs.aws.amazon.com/nova/latest/userguide/what-is-nova.html). A listed or active profile cannot establish invocation permission. [Converse requires bedrock:InvokeModel](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html). Scope it to the selected inference profile and the underlying model resources in every destination Region required by the [profile policy](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-prereq.html). Check organizational restrictions on those Regions. Use the Lambda execution role in a future deployment. No streaming, provisioning or administrative permissions are needed for the inference scripts.

**Each command below explicitly authorizes potentially billable inference.** The scripts require `--live` independently of the HTTP mode and do not require the local HTTP secret. Start with one bounded logical Converse call against the annotated Hinglish report 21. Check provider errors, schema validity and expected sample fields before continuing. A sample mismatch can occur even on a successful invocation.

```powershell
.\.venv\Scripts\python.exe -m scripts.verify_bedrock --live
```

Select `--report 1`, `11` or `21` for English, Hindi or Hinglish. Default verification makes one request. Only add `--retry` with authorization for a second attempt. It allows one correction for malformed or truncated output or a two-second backoff on throttling. Usage aggregates returned token counts. Verification emits sanitized diagnostics and synthetic validated facts without evidence. Failed model calls may lack usage metadata.

Only after reviewing that result, evaluate three examples (one per language). Set the limit to 30 for a separately approved full evaluation. Allowed limits are 1–30. The default is three.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --limit 3 --delay 30 --retries 1
```

The smoke test above can make up to six calls. The following separate run starts from the first report again and can make up to 60 calls. Do not run both without authorizing their combined cost.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --limit 30 --delay 30 --retries 1
```

The evaluator sends only the fixed synthetic text and extraction instructions. It intentionally includes adversarial examples for model assessment. The interactive prefilter has its own offline tests. There are no executable tools, weather calls or database writes. The same schema and evidence validator run on each response. Individual response and validation errors are scored as failures and the next report runs. The process exits nonzero if any report fails, even when status is `complete`. Authentication, authorization, configuration and other systemic errors stop the run. Throttling, timeouts and service unavailability allow up to two extra attempts per report with exponential backoff before stopping. No automatic correction of invalid extractions occurs in the benchmark.

`--delay` is a minimum interval in seconds. The runner waits at least 60 divided by `BEDROCK_CALLS_PER_MINUTE` between calls. One retry waits 30 seconds with the example settings. The default of two retries waits 30 and 60 seconds. Set `--retries 0` for a single attempt per report. Allow for the extra paid calls when choosing a limit. A 30-report run with two retries can make up to 90 calls. Check quotas before authorizing a run.

The runner prints progress and atomically replaces the JSON checkpoint after each report under ignored `data/evaluations/`. CSV is a derived file with one row per report. Both include error codes, validation diagnostics, tool field names, stop reasons, retry counts and metrics. Neither retains report text or model prose. To resume, pass the printed JSON path, for example:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --resume .\data\evaluations\<timestamp>.json
```

Version 3 records model ID, Region, inference parameters, prompt/tool and corpus fingerprints, request limit, effective delay, rate and retry budget. Resume restores the saved delay and retries. Incompatible settings and older checkpoint formats are refused. Leave older exports untouched. Only one evaluator can hold the local directory lock. Independent runs still incur separate charges.

Before each SDK call the runner writes a provisional failure. It also checkpoints transient failures before sleeping. After interruption, resume skips all recorded rows including failures and uncertain dispatches. A crash between checkpoint and response persistence can therefore sacrifice one result. Check `unknown_attempts` and `outcome_unknown` before interpreting totals. The runner cannot establish billing for lost responses. When credentials expire, restore the local profile before resuming.

## Metric definitions

Overall and per-language metrics use the same rules, grouped by the annotation language. Let N be attempted reports, including failures. Skipped reports are requested minus N. Validated plus failed equals N. A partial run does not measure the entire corpus. Null denominators yield null. Invalid responses earn no exact-match credit, produce no predicted labels and contribute no claims to the unsupported-claim denominator.

| Metric | Calculation |
| --- | --- |
| People-count and children-count accuracy | Exact matches of each field, including correct unknowns, divided by N |
| Field accuracy | Correct fields across the 12 fields of Facts divided by 12 × N. Scalars match exactly. Lists are compared as sets with null and empty treated as no claims. |
| Vulnerability precision | Correct predicted report and factor pairs divided by all predicted pairs |
| Vulnerability recall | Correct predicted pairs divided by all annotated pairs |
| Vulnerability F1 | Micro-average 2TP / (2TP + FP + FN) over report and factor pairs |
| Schema validity | Responses passing JSON, schema, count and evidence checks divided by N |
| Missing-information accuracy | Predictions whose derived mandatory missing set exactly matches the independent annotation divided by N |
| Unsupported generation | Emitted scalar values and distinct list elements absent from the corresponding annotation divided by all emitted values across validated Facts. This measures annotation disagreement, not clinical truth. |
| Mean and p95 latency | Sum of SDK call durations per report including setup and retries, excluding scheduled sleeps. Arithmetic mean and nearest rank at ceil(0.95 × timed reports). |
| Token usage | Input and output token sums separately, with counts of reports with available usage for each. The *_attempts coverage fields count individual calls reporting each token type. Missing usage stays unknown. |

The `model_invocations` field (also `requests` for compatibility) counts observed Converse attempts including retries and service errors. Setup failures before Converse count as zero. Unknown dispatches are listed separately. For a rough usage estimate, divide each token sum by its individual call coverage and multiply by the planned number of calls. Check current pricing for the chosen model and profile. A 768-output-token cap is a limit, not a measurement. Report the number of failed attempts and coverage alongside estimates. Do not extrapolate accuracy or operational safety from this small synthetic corpus.

## Analytics import

Analytics stays pending by default. After inspecting a complete, genuine, 30-report Sydney Nova Micro checkpoint, explicitly export its aggregate metrics offline.

```powershell
.\.venv\Scripts\python.exe -m scripts.export_ai_metrics .\data\evaluations\<timestamp>.json
npm.cmd --prefix frontend run build
```

The exporter checks dataset identity, language order, completion, attempt counts and service response markers. It rejects uncertain dispatches and recomputes numeric aggregates only. Service markers indicate SDK response metadata and cannot authenticate a hand-edited file. Use trusted checkpoints only. Never copy raw checkpoints into the frontend. The generated `frontend/src/bedrock-metrics.json` is ignored by Git and included only in builds where it exists. Remove that generated file and rebuild to restore the pending view. No browser inference calls are involved.

## Disclosure

ChatGPT and OpenAI Codex assisted with design, implementation, synthetic annotations, testing and documentation for AWS Winter Hacks 2026. The dataset has no independent human adjudication. Review language coverage and assumptions before relying on any results.

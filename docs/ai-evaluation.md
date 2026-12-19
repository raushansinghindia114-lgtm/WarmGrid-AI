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
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --limit 3
```

The evaluator sends only the fixed synthetic text and extraction instructions. It intentionally includes adversarial examples for model assessment. The interactive prefilter has its own offline tests. There are no executable tools, weather calls or database writes. The same schema and evidence validator run on each response. The runner stops on service errors and records the attempted subset. Inspect errors and attempted count before interpreting results.

The runner writes timestamped, ignored files in `data/evaluations/`. JSON contains model, Region, time, requested and attempted totals, summary and per-report scores. CSV contains one row per attempt. Neither retains model prose. Record the Git revision with any published measurements. Temperature zero and fixed input order improve reproducibility but outputs can change across invocations.

## Metric definitions

Let N be attempted reports, including failures. Null denominators yield null. Invalid responses earn no exact-match credit, produce no predicted labels and contribute no claims to the unsupported-claim denominator.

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
| Mean and p95 latency | Wall-clock milliseconds including SDK setup and retries for timed attempts. Arithmetic mean and nearest rank at ceil(0.95 × timed attempts). |
| Token usage | Input and output token sums separately, with counts of attempts reporting each. Missing usage stays unknown. |

For a usage estimate after a representative run, divide each token sum by its reporting count and multiply by the planned number of calls. Check current pricing for the chosen model and profile. A 768-output-token cap is a limit, not a measurement. Report the number of failed attempts and coverage alongside estimates. Do not extrapolate accuracy or operational safety from this small synthetic corpus.

## Disclosure

ChatGPT and OpenAI Codex assisted with design, implementation, synthetic annotations, testing and documentation for AWS Winter Hacks 2026. The dataset has no independent human adjudication. Review language coverage and assumptions before relying on any results.

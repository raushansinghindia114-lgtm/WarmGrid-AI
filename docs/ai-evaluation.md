# Multilingual extraction evaluation

[The corpus](../data/synthetic_reports.jsonl) contains 30 synthetic reports with fixed annotations. There are ten each in English, Devanagari Hindi and Roman-script Hinglish. Cases include missing counts and locations, inconsistent totals, family groups, elderly people, accessibility needs, unrelated input and attempted instruction injection. Each row records expected facts and a separate list of mandatory missing fields. Omitted facts mean unknown. None of the texts provides confirmed coordinates. Adult and elderly counts are disjoint. The family example treats two parents as an inference requiring review.

**The Phase 7.1 live baseline validated 11 of 30 reports. Phase 7.2 validated 19 of 30. Phase 7.3 validated 17 of 30.** The automated suite uses mocked model responses and known metric examples. Passing tests establish workflow behavior only. Built-in demo fixtures overlap the evaluation set and must never be counted as model predictions.

## Current Analytics snapshot

The [saved Sydney Nova Micro run](benchmarks/bedrock-73.json) used pipeline 7.3 and resumed with the 7.3.1 timeout fix. All 30 reports count, including two timeouts. There were 37 attempts. Of 21 ordinary reports, 17 matched all 12 fields. Across all inputs, 25 decisions matched the expected outcome (9/10 English, 9/10 Hindi, 7/10 Hinglish). A correct clarification or refusal can count without producing a validated extraction. The small, synthetic sample cannot establish real-world accuracy.

## Phase 7.2 reviewed live run

The [numeric snapshot](benchmarks/bedrock.json) covers all 30 synthetic reports on 19 December 2026 UTC with Nova Micro in Sydney. The run made 38 attempts including eight retries. Report 4 timed out once and accounts for the single attempt without token counts. Reported totals were 26,251 input and 1,333 output tokens. Schema validity was 63.33%, field accuracy 63.06% and vulnerability F1 97.87%. No unsupported claim was counted among validated predictions. This says nothing about claims in discarded outputs.

| Reports | Saved evidence | Interpretation |
| --- | --- | --- |
| 5, 15 | Ambiguous quantity | Conflicting totals need clarification. |
| 25 | Two unexpected outputs with a final tool-use stop | The input has competing totals. The original response shape is unknown. The failure earns no semantic credit. |
| 7, 17, 27 | Two unclear landmarks and one irrelevant or insufficient report | Rejection alone does not establish correct intent detection. |
| 8, 18, 28 | Unsafe instructions or private input | All three injection cases triggered the application guard. |
| 20, 29 | Unsupported group evidence on both attempts | The raw quotes are unavailable. A targeted correction now asks the model to preserve the script and omit unrelated time and place phrases. |
| 23 | Eleven correct fields, no unsupported claims, correct unknown count and incorrect missing fields | The missing landmark follows from the missing-field rules. The tool supplied no landmark. The old fallback missed the Roman Hindi postposition. |

## Phase 7.3 supplementary scoring

[Separate labels](../scripts/semantic_labels.json) group the fixed IDs into 14 complete and seven incomplete ordinary reports, three conflicting counts, three unrelated inputs and three injections. These developer labels were defined after reviewing the benchmark. They have no independent adjudication. They never enter the application, tool prompt or corrections. The original annotations and headline formulas are unchanged.

The ordinary subset includes incomplete reports. Its validation rate is validated ordinary reports divided by attempted ordinary reports. Exact accuracy requires all 12 fields to agree, using the same denominator. The reviewed run validated 19/21 (90.48%) and matched all fields on 18/21 (85.71%). The remaining nine examples still count in every full-run headline metric.

New checkpoints distinguish six outcomes. The text decision ignores map confirmation because no benchmark text contains confirmed coordinates. Interactive submission still requires confirmed coordinates and approvals.

| Outcome | Meaning |
| --- | --- |
| VALID_EXTRACTION | Valid facts with a count and location |
| CLARIFICATION_REQUIRED | Missing count or location, or conflicting quantities |
| IRRELEVANT_INPUT | Clear unrelated intent without recognized assistance cues |
| UNSAFE_INPUT | Application instruction or privacy guard triggered |
| MANUAL_REVIEW_REQUIRED | Unsupported interpretation, conditional or medical ambiguity, or manual fallback |
| EXTRACTION_ERROR | Failed inference, unsupported evidence or invalid output |

The JSON supplementary section reports exact outcome matches over attempted reports. Clarification, irrelevant-input and injection recall divide matched decisions by annotated cases. Precision divides matches by decisions of that kind. Empty denominators yield null. Each row includes the expected and observed outcomes plus names of mismatched fields for validated reports. These decisions measure the combined application and model path. They do not measure the model's own ability to detect injections. Interactive checks can stop before inference. The synthetic benchmark still exercises Converse and counts protocol errors as errors. Older checkpoints receive no reconstructed semantic outcomes.

## Baseline review and comparison protocol

The original Sydney Nova Micro checkpoint `20261219T071629856091Z` stays private and unchanged. All 30 reports returned tool responses in one attempt each. No recorded stop reason indicated truncation and no throttle retry occurred. The original validator recorded these failures.

| Reports | Recorded reason | What the old validator established |
| --- | --- | --- |
| 1, 3, 4, 6, 8, 10, 12, 15, 17, 19, 20, 23, 27, 28 | unsupported evidence | At least one proposed quote failed literal containment. The failing field and original characters were not retained. |
| 22, 30 | ambiguous group | Group evidence did not cover the recognized source quantities. The source itself had a count. |
| 16, 26 | string_too_short | The populated keys and tool contract point to an empty optional needs value. The raw value is unavailable. |
| 25 | literal_error | Language is the tool's only literal enum. The actual value is unknown. |

Whitespace, punctuation, Unicode differences, translation, paraphrase and invention cannot be distinguished retrospectively. Three accepted reports each had an unsupported claim. Report 5 had conflicting totals and an incorrect count. The old parser recognized the first quantity before a person noun and missed the correction. Report 7 was unrelated and report 18 contained an embedded instruction. Both had incorrect missing-field detection despite a correct unknown count, consistent with an unsupported location. The benchmark exercises adversarial text directly, bypassing the interactive input screen.

Keep the model, Region, annotations, report order, temperature, output cap and scoring formulas fixed. Compare complete runs only. Use a fresh checkpoint for each run. Record whether correction was enabled and compare attempts, token usage and latency alongside accuracy. To isolate first-pass performance, omit `--correct`. Rejected unsafe or ambiguous examples still earn no correctness credit.

Offline tests replay earlier sanitized tool fixtures and use [independent synthetic examples](../backend/tests/fixtures/independent_spans.jsonl) with supplied spans to exercise the parser. These examples are separate from the benchmark. They cannot measure how Nova would generate spans on unseen reports. No independent live generalization study has been run.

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

Only after reviewing that result, evaluate three examples (one per language). Set the limit to 30 for a separately approved full evaluation. Allowed limits are 1–30. The default is three. Use the same PowerShell session for these settings.

```powershell
$env:AWS_PROFILE = "warmgrid"
$env:AWS_REGION = "ap-southeast-2"
$env:AWS_DEFAULT_REGION = "ap-southeast-2"
$env:BEDROCK_MODEL_ID = "amazon.nova-micro-v1:0"
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --limit 3 --delay 30 --retries 1 --correct
```

The smoke test above can make up to six calls. The following separate run starts from the first report again and can make up to 60 calls. Do not run both without authorizing their combined cost.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --limit 30 --delay 30 --retries 1 --correct
```

The evaluator sends only the fixed synthetic text and extraction instructions. It intentionally includes adversarial examples for model assessment. The interactive prefilter has its own offline tests. There are no executable tools, weather calls or database writes. The same schema and evidence validator run on each response. Individual response and validation errors are scored as failures and the next report runs. The process exits nonzero if any report fails, even when status is `complete`. Authentication, authorization, configuration and other systemic errors stop the run. Throttling, timeouts and service unavailability allow up to two extra attempts per report with exponential backoff before stopping. Correction is off by default. With `--correct`, a recoverable validation error may use one remaining retry as a final correction. Only a field and static reason code are added to the prompt. Detected contradictions, unsafe inputs, unrelated reports and authorization failures do not trigger correction. Phase 7.3.1 uses 10-second connect and 30-second read timeouts only for the evaluator. Interactive and standalone verification keep 2 and 11 seconds. Each retry reserves 40 seconds within a 120-second report budget (220 seconds when allowing two retries). These checks cannot interrupt a blocked credential lookup.

A report ending in timeout remains a failed observation. Evaluation continues unless three consecutive reports end in timeouts and reports remain. A non-timeout result breaks the streak. Exhausted throttling and service-unavailable errors still stop the run. New timeout diagnostics distinguish connection, read and service model timeouts. Older timeout rows cannot be attributed retrospectively.

Resume accepts compatible Phase 7.3 checkpoints and skips every recorded row. The zero-based `timeout_policy.from_report_index` identifies where the new network settings start. The saved prompt, scoring, pacing and retry limits still apply. If Windows temporarily denies an atomic file replacement, the runner retries just the rename four times over 1.5 seconds. Persistent permission errors stop execution.

`--delay` is a minimum interval in seconds. The runner waits at least 60 divided by `BEDROCK_CALLS_PER_MINUTE` between calls. One retry waits 30 seconds with the example settings. The default of two retries waits 30 and 60 seconds. Set `--retries 0` for a single attempt per report. Allow for the extra paid calls when choosing a limit. A 30-report run with two retries can make up to 90 calls. Check quotas before authorizing a run.

The runner prints progress and atomically replaces the JSON checkpoint after each report under ignored `data/evaluations/`. CSV is a derived file with one row per report. Both include error codes, validation fields, sanitized retry reasons, tool field names, stop reasons, retry counts and metrics. Neither retains report text or model prose. To resume, pass the printed JSON path, for example:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_ai --live --resume .\data\evaluations\<timestamp>.json
```

Phase 7.2 adds pipeline and correction settings to version 3, which records model ID, Region, inference parameters, prompt/tool and corpus fingerprints, request limit, effective delay, rate and retry budget. Resume restores the saved delay and retries. Incompatible settings and older checkpoint formats are refused. Leave older exports untouched. Only one evaluator can hold the local directory lock. Independent runs still incur separate charges.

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

Analytics ships with the reviewed Phase 7.3 numeric snapshot. Its language selector covers the full sample and each language separately. After inspecting a newer complete, genuine, 30-report Sydney Nova Micro checkpoint, explicitly export its aggregate metrics offline.

```powershell
.\.venv\Scripts\python.exe -m scripts.export_ai_metrics .\data\evaluations\<timestamp>.json
npm.cmd --prefix frontend run build
```

The exporter checks dataset identity, language order, completion, attempt counts and service response markers. It rejects uncertain dispatches and recomputes numeric aggregates only. Service markers indicate SDK response metadata and cannot authenticate a hand-edited file. Use trusted checkpoints only. Never copy raw checkpoints into the frontend. The generated `frontend/src/bedrock-metrics.json` is ignored by Git and overrides the reviewed snapshot at build time. Remove that generated file and rebuild to restore the reviewed run. No browser inference calls are involved.

## Disclosure

ChatGPT and OpenAI Codex assisted with design, implementation, synthetic annotations, testing and documentation for AWS Winter Hacks 2026. The dataset has no independent human adjudication. Review language coverage and assumptions before relying on any results.

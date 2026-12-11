# AgentForge benchmark suite

The suite contains ten independent tasks. The historical pagination task restores `k7214848-cyber/agentforge-pr-demo` at `363f5619fb46535f9ce02179df8619abae467432`. Nine additional synthetic tasks are pinned by immutable fixture manifests. See the [task catalog and methodology](TASKS.md). The runner generates a fresh specification for comparison and runs the existing planning, coding, correction and review stages against the saved approved version.

## Run

For version selection, matched strategy commands, and the distinction between deterministic functional success and workflow success, see [Workflow architecture](WORKFLOWS.md) and the [Phase 5 comparison](COMPARISON.md).

Start the Linux Docker daemon and build the verification image if needed. Configure the Gemini key in the project root's ignored `.env`. A GitHub token is optional for a public source snapshot and required if the repository is private.

```powershell
docker build -t agentforge-python:local sandbox-images
python -m benchmarks.run --task pagination
python -m benchmarks.run --task pagination --repeat 5
python -m benchmarks.validate --concurrency 4
python -m benchmarks.run --suite all --provider groq --model openai/gpt-oss-120b --suite-manifest benchmarks/results/suites/my-suite.json
python -m benchmarks.run --suite all --difficulty hard --repeat 3
python -m benchmarks.report
python -m benchmarks.report --format json
python -m benchmarks.report --format csv
```

To reproduce the Groq trial, set `GROQ_API_KEY` in `.env` and run:

```powershell
python -m benchmarks.run --task pagination --provider groq --model openai/gpt-oss-120b
python -m benchmarks.report --provider groq --model openai/gpt-oss-120b
```

The Groq profile uses published reference rates of $0.33 per million input tokens and $0.71 per million output tokens. These are estimates and may differ from actual charges. [Groq model documentation](https://console.groq.com/docs/models)

The CLI does not require the dashboard, API or normal worker. Each trial has an isolated SQLite database and temporary filesystem. GitHub is used only to fetch the historical pinned base during ordinary runs. The existing interactive `--publish-draft` option is restricted to a single historical pagination trial and is unavailable for suites.

Suites default to one worker. Use `--concurrency` for up to four isolated trials, `--category` and `--difficulty` to filter tasks, `--prioritize` to order selected task IDs first, and `--cooldown` to pace dispatch. `--max-suite-cost` reserves each live trial's possible estimated spend and charges the full reservation when usage is incomplete. `--max-suite-seconds` limits suite wall time. Daily quota or exhausted budgets leave remaining jobs marked `NOT_EXECUTED` in the suite manifest. Use `--resume PATH` with the original provider and model settings to continue; it preserves completed results and records abandoned run IDs. The remaining time and cost budgets are preserved unless explicitly revised.

The **Benchmarks** dashboard reads the local evidence directory. Restart the API after updating the backend and rebuild the frontend to see the new tab. Use `BENCHMARK_RESULTS_DIRECTORY` if the API should read an alternate evidence directory.

Default model and budgets come from `tasks/pagination.json`. Use `--provider` to select one provider and `--model` to select the exact model. A model without a built-in rate profile requires explicit `BENCHMARK_INPUT_USD_PER_MILLION` and `BENCHMARK_OUTPUT_USD_PER_MILLION`. Actual provider billing remains unavailable. Automatic fallback is disabled for benchmark reproducibility. A daily quota response stops retries and ends the repeat series.

## Isolation and success criteria

The runner validates the full base SHA and the SHA-256 manifest of every retrieved file. It passes only scoped source text to the model. It never fetches a reference patch, branch tip or Git history. Edits can replace only the approved source file. The candidate runs offline under the existing non-root, read-only Docker restrictions.

The candidate receives HTTP requests for protected checks. Expected responses and the pass/fail comparison stay in the trusted runner. Pytest must report the task's required regression pass count, and every protected case must pass. Bandit and code review must also pass, with no blocking findings. Corrections receive check statuses without hidden test logs. The probe runs in the candidate's process and its output is untrusted. For hostile candidates, a stronger black-box service boundary would be needed.

Per-command Docker timeouts and a trial-wide timeout bound runtime. Cleanup identifies only containers labeled with the trial ID. The result directory is ignored by Git. It includes metadata and hashes, both specifications, approval, generated patch when available, verification and raw test output, review, execution trace, and summary. Keep generated source and logs local when evaluating private repositories.

## Local evidence

Two live trials restored the exact pinned commit and reached Gemini analysis. Both failed with HTTP 429 before coding. The second response identified a daily quota limit. The trials took 8.718 s and 6.672 s, with two and one model requests respectively. Tokens and cost were unavailable, and neither trial generated a patch or published a PR.

A separate Docker evaluator check ran against the real pinned snapshot and a temporary corrected fixture. The baseline passed 1 of 3 regression tests and 2 of 6 protected cases. The corrected fixture passed all 3 regression tests, all 6 protected cases, and Bandit.

The first live Groq trial produced an agent-generated `inventory.py` patch and passed all three regression tests, all six protected cases, Bandit, and AI review with no findings. Run `b62521c066544499bf4e13fa127a01f2` used five model requests, 4,802 input tokens and 1,715 output tokens. It completed in 18.829 s at an estimated $0.00280231 with zero retries and no unplanned human intervention.

The next three trials used the same pinned task, model, and budgets. All passed. Across the four trials, average wall time was 27.051 s. Two trials needed provider retries after temporary HTTP 429 errors, for six retries total. No trial needed a coding correction or unplanned human intervention. The two trials with complete usage averaged $0.002854 in estimated cost. Complete per-trial usage and cost are unavailable for the two trials with rate-limited requests. Four trials on one task do not establish a provider-wide success rate.

### Ten-task first pass

All ten evaluators passed Docker preflight. The first live suite reached coding on all ten tasks, with eight verified successes and two failures. The transaction task passed verification on its first candidate, but review flagged missing imports that the patch had not removed; later corrections changed the request contract and failed verification. The cart task also passed verification on its first candidate. Review incorrectly assumed that omitting a code produced `None`, although the existing field defaulted to an empty string. The correction then exhausted provider retries after HTTP 429 responses and an invalid structured response. The suite left the protected expectations and workflow version unchanged.

The first pass averaged 51.150 s per trial, with a 38.922 s median. Six of ten tasks passed on their first coding attempt, and two more passed after correction. One trial had complete usage and an estimated cost of $0.002772. No trial required unplanned human intervention. See the [task catalog](TASKS.md) for the historical versus synthetic breakdown.

Both prioritized follow-up trials passed. Phase 4 therefore recorded 12 executions, 10 successes and 2 failures, with all ten distinct tasks solved. The campaign marked 18 planned repetitions `NOT_EXECUTED` at the estimated-cost reservation limit. Mean wall time was 47.774 s, median was 38.922 s, and the 90th percentile was 68.688 s. Eleven runs retried the model provider, for 59 retries total. Four began a coding correction, and two ultimately succeeded after correction. Usage was complete for one trial, with an estimated cost of $0.002772. The other eleven have unavailable full costs, so neither a campaign-average cost nor cost per successful task is reported on incomplete data.

The combined report is `results/phase4-report.json` or `results/phase4-report.csv`, as generated from the first-pass and repeat manifests. `results/evaluator-validation.json` contains all ten Docker preflight results. See the [failure analysis](FAILURE_ANALYSIS.md) for the failed trials and proposed follow-up work.

## Phase 6 adaptive comparison

Use `--compare-adaptive` with a fixed direct provider to compare single-agent, V2, and adaptive execution starting at the same approved specification. The historical `--compare` mode still runs the three Phase 5 workflows. See [Phase 6 evaluation](PHASE6.md) for the matched controls, Gateway budget constraints, and pilot artifacts.


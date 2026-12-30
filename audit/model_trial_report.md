# Isolated Blind Model Trial Report

## Protocol

This trial ran an independent external AI model (`gpt-6.3-astra` via OpenAI Codex CLI `--json`) inside a physically isolated clean-room workspace containing only the starter source tree and task environment. Hidden tests, solutions, checkpoints, and audit files were absent during every model turn and were never shown or applied to the trial workspace.

## Measured Results

| Step | Stage | Model | Input / Output Tokens (API Metered) | Wall Time | Outcome |
| ---: | :--- | :--- | :--- | ---: | :--- |
| 1 | blind_model_attempt_M1 | gpt-6.3-astra | 17343 / 844 | 20.561 s | edited 1 file(s) |
| 2 | blind_model_attempt_M2 | gpt-6.3-astra | 19463 / 79 | 5.992 s | edited 0 file(s) |
| 3 | blind_model_attempt_M3 | gpt-6.3-astra | 19576 / 120 | 6.779 s | edited 0 file(s) |
| 4 | blind_model_attempt_M4 | gpt-6.3-astra | 17819 / 80 | 5.397 s | edited 0 file(s) |
| 5 | blind_model_live_grading | gpt-6.3-astra (cumulative clean-room diff) | 0 / 0 | 40.247 s | exit 1;     raise RuntimeError( | RuntimeError: patch reference did not apply: patch does not apply: context does not match |

## Calibration Summary

- Total API-metered tokens consumed: `74201` input tokens, `1123` output tokens.
- Distinct files modified autonomously by the blind model: `1` (`environment/app/sla_engine.py`).
- Complete unified diff preserved in `audit/model_trial_diff.patch` (`1089` bytes), verified clean with `git apply --check`.
- Final blind model live grading outcome: `exit 1` (`exit 1;     raise RuntimeError( | RuntimeError: patch reference did not apply: patch does not apply: context does not match`).

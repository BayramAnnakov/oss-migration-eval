# oss-migration-eval

[![selftest](https://github.com/BayramAnnakov/oss-migration-eval/actions/workflows/selftest.yml/badge.svg)](https://github.com/BayramAnnakov/oss-migration-eval/actions/workflows/selftest.yml)

**Decide — rigorously — whether to move an expensive LLM pipeline to a cheaper or open-source model.** A Claude Code skill that estimates *cost savings vs accuracy loss*, finds the most probable replacement models, and produces an honest go/no-go verdict with error bars.

The uncomfortable truth this skill is built around: **most eval "winners" are single-sample noise.** A real experiment crowned a decisive 9.00/10 winner off one generation per cell; a 5-seed rigor pass dropped it to 7.00 ± 2.0 — mid-pack in a six-way statistical tie. Within-model variance across seeds nearly equalled the entire between-model ranking. So the honest output is often *"no clear winner — here's the tradeoff, and here are the models you can safely rule out."* Saying that is a success, not a failure.

## What it does

Given a recurring, expensive LLM task (lead scoring, extraction, classification, outbound copy, …), it:

1. **Finds the fattest tasks** worth migrating (pairs with [`token-audit`](https://github.com/BayramAnnakov/token-audit-skill)).
2. **Frames the accuracy metric** — deterministic for structured output, a blind panel for subjective.
3. **Builds a human-validated golden set** on your frontier model, *including hard and false-trigger trap cases*.
4. **Shortlists candidates** live from quality (Artificial Analysis) and usage (OpenRouter) leaderboards — never a hardcoded list.
5. **Sweeps** each candidate provider-pinned across multiple seeds, recording measured cost + latency.
6. **Grades with error bars** and reports **statistically tied vs clearly worse** — you can only reliably name the losers, not a winner.
7. **Optionally optimizes** the gap with a prompt-tuning loop (train/test/val discipline; pairs with `autoresearch`).
8. **Deploys via orchestration** — the smart model orchestrates, the cheap model does the narrow task; local via Ollama; fine-tuning as a last resort.

## Why it's different — the honesty guardrails

Baked in, because a naive eval lies to you:

- **≥ 3 seeds, default 5** — single-seed rankings are noise; every number ships with a 95% CI.
- **"Tied" means *not separable at this n*, not *equivalent*** — it prints the minimum difference detectable at your sample size.
- **Case-clustered statistics** — at temperature 0 the per-seed repeats are near-replicates, so effective *n* = cases, not cells.
- **Provider-pinned to highest precision** — unpinned OpenRouter routing silently serves fp4/int4 vs fp8/bf16 call-to-call; a benchmark lottery.
- **Deterministic checks beat the LLM judge** — a "is this number actually in the input?" check disagreed with the judges' fabrication flags, and was right.
- **Mandatory hard + trap cases** — easy-only golden sets over-claim "solved."
- **Human-validated oracle, enforced** — the scripts refuse to grade against a reference no human signed off on.
- **Refuses bad-fit candidates** — one-off tasks, no checkable output, safety-critical quality bars, or a frontier baseline that isn't itself stable.

## How this differs from a general eval framework

[promptfoo](https://github.com/promptfoo/promptfoo), [DeepEval](https://github.com/confident-ai/deepeval), and [RAGAS](https://github.com/vibrantlabsai/ragas) are general-purpose LLM eval tools — CI-gated quality checks, RAG-specific metrics, red-teaming. They answer *"is this output good?"* This skill answers a narrower, different question: *"can I stop paying for the expensive model on this one task, and how do I know for sure?"*

| | General eval frameworks (promptfoo, DeepEval, RAGAS) | oss-migration-eval |
|---|---|---|
| Question answered | Is this output good? | Can I swap this model for a cheaper one, safely? |
| Typical output | A score or pass/fail gate | A go/no-go verdict with error bars, or an honest "no clear winner" |
| Seeds / repeats | Usually 1 run per case | ≥ 3 (default 5) — single-seed rankings are treated as noise, not a result |
| OpenRouter provider/quant pinning | Not handled | Built in and enforced (`pick_candidates.py`, `run_sweep.py`) — unpinned routing silently serves a different quantization call-to-call |
| Statistical tie handling | Not typically reported | Pairwise z-test; "tied" is reported as *insufficient evidence*, never papered over into a false winner |
| Business framing | Technical quality score | Cost-savings vs. accuracy-loss tradeoff table, for a decision a human makes |

If you need general-purpose CI eval gates or RAG metrics, those tools are the right fit. If the question is specifically "can I downshift this one expensive, recurring task," this skill is built for exactly that decision.

## Install

Clone into your Claude Code skills directory:

```bash
git clone https://github.com/BayramAnnakov/oss-migration-eval.git ~/.claude/skills/oss-migration-eval
```

Then just ask Claude Code things like *"can a cheaper model replace my lead-scoring pipeline?"*, *"am I overpaying for this LLM task?"*, or *"evaluate OSS alternatives for X."*

## Quick start (manual harness run)

The `templates/` are scaffolds you copy into a working directory and adapt:

```bash
mkdir eval && cd eval && cp ~/.claude/skills/oss-migration-eval/templates/* .
# 1. write tasks.py (schema documented at the top of build_golden.py)
python3 preflight.py validate         # catch schema mistakes for free, before anything costs money
export OR_KEY=<your-openrouter-key>
python3 preflight.py estimate         # live pricing -> worst-case $ ceiling + a credit check
python3 build_golden.py        # propose references on the frontier model -> STOP, a human validates them
python3 pick_candidates.py discover   # live open-weight models + pricing
python3 pick_candidates.py pin        # highest-precision provider pins
python3 run_sweep.py           # N-seed, provider-pinned, resumable sweep
python3 grade.py               # deterministic metrics + cost/accuracy tradeoff table (no API calls)
python3 judge.py               # blind multi-family panel for subjective tasks
python3 build_report.py        # assembles outputs/report.md from the above - fill in the <FILL IN> spots
```

A full reference run (9 models × 8 cases × 5 seeds + a 3-judge panel) costs about **$1** on OpenRouter. Never cut seeds to save cents.

## Testing the templates

`templates/selftest.py` is an offline regression suite for the harness logic itself (grading, split
assignment, sweep resume, schema validation, report assembly) — no API key or network access needed.
CI runs it on every push/PR (`.github/workflows/selftest.yml`):

```bash
python3 templates/selftest.py
```

Run it after modifying any template, before trusting it against real API spend.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- Python 3.9+ (standard library only — no dependencies)
- An [OpenRouter](https://openrouter.ai) API key with a few dollars of credit

## Credits

Methodology by **Bayram Annakov**, taught in the AI-Native Product / Productivity course. The rigor guardrails come from a self-red-teamed evaluation whose headline reversed under scrutiny — the story that motivates every rule in [`references/rigor.md`](references/rigor.md).

## License

MIT — see [LICENSE](LICENSE).

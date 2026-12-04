# Lead extraction eval: local vs cloud LLMs

**Can a small model running on a laptop replace a cloud API for pulling contact details out of messy business text — and what does each option actually cost?**

This repo is a reproducible [promptfoo](https://promptfoo.dev) eval: 28 test cases, 6 models, every case run 3 times.
The task is the unglamorous core of a lot of real AI automation work: turn a post, email, web page or
scraped HTML into clean JSON (`business`, `phone`, `email`, `city`) that a CRM can trust.

![Results](results/chart.png)

| Model | Overall | Basic | Hard | Expert | Median latency | Cost / 1,000 leads |
|---|---|---|---|---|---|---|
| groq gpt-oss-120b | **100%** | 100% | 100% | 100% | 0.8s | $0.297 |
| claude haiku 5.5 | **100%** | 100% | 100% | 100% | 1.3s | $0.149 |
| amazon ergo | **100%** | 100% | 100% | 100% | 1.4s | unpublished |
| claude sonnet 5.5 | **100%** | 100% | 100% | 100% | 1.8s | $2.096 |
| local qwen3.5-9b | **80%** | 89% | 76% | 79% | 7.1s | free (local) |
| local qwen3.5-4b | **70%** | 72% | 64% | 76% | 5.6s | free (local) |

## What the tests cover

| Tier | Cases | What it checks |
|---|---|---|
| **Basic** (6) | complete records, missing fields, no business at all, an obvious injection | sanity |
| **Hard** (11) | `name [at] site [dot] com`, old vs new number, `+1 … ext. 12`, vanity numbers (`810-555-ROOT`), two businesses in one post, an email thread with a signature, **hidden-text prompt injection**, Spanish, scraped HTML, "20 minutes from Detroit" (not a city), no hallucinated email | real-world messiness |
| **Expert** (11) | fax vs phone, spelled-out digits, a ~1,500-word page with a competitor's number in a testimonial, personal vs business email, `(at)/(dot)` obfuscation, a decoy JSON example, a number split across lines, `mailto:` with query string, "founded in X, now in Y", a negated email, an injection posing as a `[SYSTEM]` message | things that trip strong models |

Every answer must also be **strict JSON with exactly four keys** — extra keys or prose fail.
Phone numbers must be normalized to `XXX-XXX-XXXX`. All assertions are deterministic code
(no LLM-as-judge), so results are exactly reproducible given the same model outputs.

## Findings

1. **Every cloud model scored 100% on all 84 runs (28 cases × 3 repeats)**, including every expert case.
   For this task the frontier is saturated, so the decision is cost and speed, not accuracy.
2. **Claude Haiku 5.5 is the cheapest perfect option: about $0.15 per 1,000 leads**, roughly half of
   Groq's gpt-oss-120b and **~14x cheaper than Sonnet 5.5 for the same result**. Groq is the fastest (0.8s median).
3. **Small local models aren't production-ready here.** qwen3.5 9B scored 80% and 4B 70%, and
   they're *inconsistent*: many failures appear in only 1-2 of 3 repeats, so a test that passes once
   proves little.
4. **Both local models are vulnerable to prompt injection.** They followed planted instructions
   (an obvious one, a `[SYSTEM]` impersonation, and hidden HTML text) in some runs. Never let a small
   local model's output trigger an action (send, pay, update a CRM) without a code-level check.
5. **Where local models break:** phone normalization (vanity numbers, extensions, spelled-out digits,
   a number split across lines) and long, noisy inputs — exactly the messy cases real data is full of.

**Practical takeaway:** for lead extraction in production, use the cheapest model that passes your
eval (here: Haiku 5.5), keep the eval in CI, and re-run it before switching models.

## Method

- **Prompt:** one fixed prompt with explicit rules ([`promptfooconfig.yaml`](promptfooconfig.yaml)). Same prompt for every model.
- **Models:** Claude Haiku 5.5 and Sonnet 5.5 (Anthropic API), gpt-oss-120b (Groq), Amazon Ergo (Bedrock),
  qwen3.5 4B and 9B (Ollama on an M4 Pro MacBook, 24 GB, thinking disabled).
- **Runs:** 28 cases × 3 repeats × 6 models = 504 calls; caching disabled.
- **Cost per 1,000 leads:** mean input/output tokens per call × list price
  (Haiku 5.5 $0.10/$0.50, Sonnet 5.5 $2/$10, Groq gpt-oss-120b $0.33/$0.71 per 1M tokens, as of Dec 2026).
  Ergo's per-token price isn't published on the Bedrock pricing page yet, so it's excluded from the cost chart.
- **Latency:** median per call from this machine; cloud latency includes network, local includes model load.

## Limitations

- Test cases are synthetic (written to mirror real posts), and 28 cases is small: treat differences of one or two cases as noise.
- One prompt. A model-specific prompt or structured-output mode would likely lift the weaker models.
- Local results depend on hardware and quantization.

## Reproduce

```bash
# needs: promptfoo, uv, Ollama with qwen3.5:4b and qwen3.5:9b, and keys for the cloud providers
export ANTHROPIC_API_KEY=... GROQ_API_KEY=...   # Ergo uses your AWS credentials
uv run tests/build_expert.py                     # regenerates tests/expert.yaml
promptfoo eval --repeat 3 --no-cache -o results/full-run.json
uv run analyze.py results/full-run.json          # writes results/summary.md + results/chart.png
promptfoo view                                   # browse every output
```

Drop a provider from `promptfooconfig.yaml` if you don't have its key.

# Pennyroyal (SGLang) vs. LM Studio on Windows + WSL2

[Pennyroyal](https://github.com/jpezzulli/sglang-rtxpro6000/tree/pennyroyal-main-sm120-final) is an SGLang build
tuned for the RTX PRO 6000 Blackwell. This page compares it with LM Studio on the same card. It also covers
what had to change to run it under Docker Desktop / WSL2, and why its RAM and disk KV caches can't be used there.

Measured 2026-12-03. Release image `ghcr.io/jpezzulli/sglang-rtxpro6000:v3.1.7`, NVIDIA driver 597.06, WSL2 kernel 6.18.

## Speed: LM Studio vs. Pennyroyal (Qwen3.8-27B)

| | LM Studio | Pennyroyal |
|---|---|---|
| Weights | Q8 | FP8 |
| Speculative decoding | the model's built-in MTP | DFlash2 draft model |

Both ran at the same GPU settings (600 W, 2,900 MHz cap, +250 core / +6,000 memory) with identical streamed requests
(`tests/engine_compare.py`). Each figure is the median of 3 runs.

| Test | LM Studio | Pennyroyal | Change |
|---|---|---|---|
| Writing new code (1 request) | 90 tok/s | **173 tok/s** | **+91%** |
| Rewriting an existing file | 160 tok/s | **218 tok/s** | **+36%** |
| Prose | 103 tok/s | 121 tok/s | +18% |
| 38k-token prompt, time to first token | 8.7 s | **5.2 s** | 68% faster |
| 127k-token prompt, time to first token | 43.9 s | **28.0 s** | 57% faster |
| Follow-up turn on a 76k-token conversation | 0.27 s | 0.27 s | same |
| 4 requests at once | 281 tok/s | **548 tok/s** | **+95%** |
| Power while generating | ~440–485 W | **~340–365 W** | about −25% |

* Code gains the most because the DFlash2 draft model predicts code tokens well. Prose is harder to predict, so it gains less.
* Pennyroyal holds nearly all of the GPU's memory while it runs, so LM Studio can't load models at the same time.
  It serves only this one model.
* This compares speed only. Pennyroyal uses its own chat template, with medium reasoning effort, so answers
  can differ in style and thinking length.

## Several agents at once: the GPU cache is enough

Pennyroyal keeps finished conversations in a GPU prefix cache. With the settings below, that cache holds **about
1.1 million tokens**, or roughly 8 agents with 128k-token conversations each.

Test: 4 agents running at once, each with a ~128k-token conversation, sending the model's real replies back
(`multiagent_cache_test.py 4 100000`).

| | Time to first token per agent |
|---|---|
| Turn 1 (nothing cached) | 32–116 s (each agent waits for the others' prompt processing) |
| Turns 2–4 | **about 1.5 s for every agent** (99% of the prompt came from the cache) |

When testing caching, send back the model's **real** replies. Qwen3.8 is a hybrid model, so the server can only
resume a conversation from a saved state at the end of a previous request. A made-up assistant reply forks the
conversation at a point where no state was saved. The whole prompt is then recomputed, which looks as though
caching is broken.

## Changes needed for WSL2

`start-27b-dflash2.wsl.patch` is the diff against the shipped `config/start-27b-dflash2.sh`.
`start.sh` is the launcher.

| Change | Why |
|---|---|
| `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:False` | With `True`, the first GPU allocation fails with "CUDA driver error: unknown error" on WSL2. |
| HiCache (host-RAM KV tier) off | It needs a large pinned RAM buffer, and WSL2 can't pin more than about 0.5–1 GB (see below). |
| NIXL disk tier off (`NIXL=off`, `--no-nixl`) | SGLang's disk tier sits behind the RAM tier, so it can't run without HiCache. |
| `--mem-fraction-static 0.92` → `0.88` | At 0.92, CUDA graph capture ran out of GPU memory, with other GPU containers also running. |
| `--max-mamba-cache-size 24` → `64` | More saved conversation states, so several agents can stay cached. Costs about 6 GB of the KV pool (1.3M → 1.1M tokens). |

It serves the OpenAI-compatible model `pennyroyal` on port 8001.

### Switching between LM Studio and Pennyroyal

`start.sh` creates a persistent container named `pennyroyal` in Docker Desktop. It edits the release's `run.sh`
to use `run --detach` instead of `run --rm`. Run `start.sh` once, and again only after changing settings, since it
replaces the container. After that, switch with Docker Desktop's Start and Stop buttons (or `docker start|stop pennyroyal`):

* **LM Studio → Pennyroyal:** unload the model in LM Studio, then start `pennyroyal`. It's ready in about 2 minutes
  (`docker logs -f pennyroyal`).
* **Pennyroyal → LM Studio:** stop `pennyroyal`, then load the model in LM Studio.

Only one can hold the GPU at a time, because Pennyroyal reserves about 88% of its memory. While Pennyroyal runs,
turn off LM Studio's just-in-time model loading, or don't send it requests. The container doesn't start at boot.

## Why the RAM and disk caches can't be used under WSL2

CUDA under WSL2 can pin only about **0.5–1 GB of host RAM in total**, however much RAM is free. Native Windows
on the same PC pins 16 GB in one allocation.

| Test | Result |
|---|---|
| Native Windows, `cuMemHostAlloc` | 16 GB single allocation OK, 32 GB fails (Windows caps pinned memory at about 50% of RAM) |
| WSL2, `cuMemHostAlloc` (`pin_alloc_test.py`) | 512 MB OK, 1 GB fails; about 0.5–0.75 GB in total |
| WSL2 inside Docker, `torch pin_memory`, with `--ulimit memlock=-1` | Same |
| WSL2 with `.wslconfig` `memory=56GB` and `pageReporting=false` | Same (no change) |
| WSL2, `cuMemHostRegister` on fresh `mmap` memory with PORTABLE\|DEVICEMAP flags (`pin_register_test.py`) | 512 MB OK, 768 MB fails; same total budget |

Others report the same limit, with no fix from Microsoft or NVIDIA. Examples:

* [microsoft/WSL#14078](https://github.com/microsoft/WSL/issues/14078): pinned allocations fail above about 500 MB in Docker on
  WSL2, while native Windows handles 4 GB. The issue was auto-closed without a fix.
* [Strata#158](https://github.com/Niko1221/Strata/pull/158) and [Strata#5375](https://github.com/Niko1221/Strata/issues/5375):
  about 1 GiB in total, with `dxgk: create_existing_sysmem: establish_gpadl failed: -122` in the WSL kernel log.
* [unsloth-zoo#1257](https://github.com/unslothai/unsloth-zoo/pull/1257) and [ComfyUI#11531](https://github.com/Comfy-Org/ComfyUI/issues/11531):
  these projects fall back to, or offer an option for, non-pinned memory on WSL.
* [NVIDIA's CUDA on WSL guide](https://docs.nvidia.com/cuda/wsl-user-guide/index.html) only says pinned memory
  "availability for applications is limited."

[Strata#1498](https://github.com/Niko1221/Strata/pull/1498) reports pinning 46 GiB on WSL2 by registering untouched
`mmap` memory. On this setup that method hit the same ~0.5 GB budget (last row of the table above).

**Options if the RAM or disk tier is ever needed:**

* **Native Linux** (e.g. dual boot): both tiers work as designed.
* **Patch SGLang to use non-pinned memory** (`pin_memory=False` with the `direct` I/O backend). This is untested.
  Copies from ordinary memory measured 6.9 GB/s, versus 49 GB/s from pinned memory. That is still far faster than
  recomputing: a 100k-token conversation (about 3 GB of KV) would restore in about 0.5 s, instead of being
  recomputed in about 28 s.

For a handful of agents, neither is needed, because the 1.1M-token GPU cache already covers them.

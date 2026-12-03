# Performance results

Measured on an **NVIDIA RTX PRO 6000 Blackwell Workstation Edition** (96 GB GDDR7, ECC on, stock limit 600 W)
running LLM inference in LM Studio. All numbers come from `tests/` scripts, run 2026-12-02.

**Short version:** the memory overclock speeds up generation by about 10%. The core offset mostly saves
power, because with clocks capped it works as an undervolt. Together with the efficient/boost switching, the MoE model
generates **~16% faster** and processes prompts **~11% faster** than stock, while drawing **less** power.

Models tested:

* **MoE:** Qwen3.6-35B-A3B (about 3B active parameters per token)
* **Dense:** Qwen3.6-27B Q8 (clock-cap tests) and Qwen3.8-27B (stability soak)

Test types:

* **Generation:** one request producing about 1,000 tokens.
* **Long prompts:** processing a 38k-token (dense) or 60k-token (MoE) prompt.
* **8 concurrent:** 8 short prompts at once.

Each test was run once at each setting, so differences of about 2% are within run-to-run noise.

---

## 1. Clock and memory offsets (the overclock)

MoE model, 500 W limit, 2,900 MHz core cap. Each row adds to the offsets of the row above.

| Memory offset | Core offset | Generation | Gen. power | Long prompts | Prompt power |
|---|---|---|---|---|---|
| 0 (stock, 13,365 MHz) | 0 | 192 tok/s | 300 W | 8,839 tok/s | 482 W |
| +2,000 | 0 | 199 tok/s | 317 W | 8,888 tok/s | 482 W |
| +4,000 | 0 | 206 tok/s | 326 W | 8,956 tok/s | 486 W |
| +6,000 (16,365 MHz, driver max) | 0 | **212 tok/s (+10%)** | 336 W | 8,991 tok/s | 484 W |
| +6,000 | +250 *(current setting)* | **211 tok/s (+10%)** | **284 W** | 9,116 tok/s (+3%) | 452 W |
| +6,000 | +500 | 208 tok/s | 258 W | 9,039 tok/s | 417 W |
| +6,000 | +1,000 (driver max) | 207 tok/s (+8%) | **238 W (−21%)** | **9,182 tok/s (+4%)** | **398 W (−17%)** |

What the table shows:

* **Memory offset is a straight speed gain.** Generation reads the whole active model from memory for every
  token, so a 22% faster memory clock gave about 10% more tokens per second.
* **The core offset is really an undervolt.** With the clock capped, a core offset reaches the same clocks at a lower
  voltage. Power falls sharply (about 100 W less during generation at +1,000) while speed barely changes.
  Prompt processing gets slightly *faster* because the card stays under the power limit more easily.
* Every step produced exactly the same output as stock, with 0 ECC errors.
* +1,000 core passed long soak tests under load, but it was later linked to a **GPU hang at idle right after boot**
  (see Incidents in the README). The current setting is **+250**, which keeps the full generation gain and
  most of the power saving.

## 2. End result vs. stock (MoE model)

| | Stock (600 W, no tuning) | Tuned, boost mode (600 W, 2,900 cap, +1,000 / +6,000) |
|---|---|---|
| Generation | ~190 tok/s | **~220 tok/s (+16%)** |
| Long prompt processing | ~8,700 tok/s | **~9,630 tok/s (+11%)** |
| Power under load | ~460–480 W | **~290–400 W** |
| Peak temperature (20-min soak) | — | 70 °C |

These figures were measured with the +1,000 core offset. At the current +250 setting, the section 1 table shows the
same generation speed and slightly higher power.

## 3. Core clock caps: which workloads actually use the core clock

All at 500 W, with no offsets.

### Dense model (Qwen3.6-27B Q8): generation is limited by memory, not the core

| Core cap | Generation | 8 concurrent | Long prompts |
|---|---|---|---|
| 2,900 | 77.3 tok/s @ 400 W | ~168 tok/s @ 347 W | 3,460 tok/s @ 488 W |
| 2,600 | 76.3 tok/s @ 349 W | 164.9 tok/s @ 298 W | 3,464 tok/s @ 494 W |
| 2,400 | 78.2 tok/s @ 337 W | ~165 tok/s @ 288 W | 3,439 tok/s @ 465 W |
| 2,200 | 76.5 tok/s @ 324 W | ~167 tok/s @ 271 W | 3,344 tok/s @ 460 W |
| 1,800 | 77.1 tok/s @ 280 W | ~160 tok/s @ 241 W | 2,963 tok/s @ 381 W (−14%) |
| 1,500 | 72.2 tok/s @ 270 W | 138 tok/s @ 228 W | 2,562 tok/s @ 326 W (−26%) |

Generation speed is flat from 2,900 MHz all the way down to 1,800 MHz while power falls about 30%, so higher core clocks are
wasted power for dense generation. Prompt processing *does* follow the core clock below about 2,200 MHz.
**For dense models, memory speed is the main lever for generation**, which is why the memory overclock matters.

### MoE model (Qwen3.6-35B-A3B): generation is limited by the core

| Core cap | Generation | Long prompts |
|---|---|---|
| 2,900 | 190 tok/s @ 275 W | 8,710 tok/s @ 464 W |
| 2,400 | 177 tok/s @ 216 W (−7%) | 8,110 tok/s @ 382 W (−7%) |
| 2,100 | 175 tok/s @ 200 W (−8%) | 7,557 tok/s @ 349 W (−13%) |
| 1,800 | 162 tok/s @ 185 W (−15%) | 6,880 tok/s @ 316 W (−21%) |
| 1,500 | 150 tok/s @ 169 W (−21%) | 6,035 tok/s @ 269 W (−31%) |

With only about 3B active parameters per token, memory isn't the bottleneck, so every cut in core clock costs speed.
Because the two model types behave in opposite ways, the switcher uses one model-independent rule: it runs
an efficient 2,400 MHz cap when idle or during short bursts, and goes to full speed (2,900 MHz, 600 W) after 30 s of sustained load.

## 4. Power limit: 500 W vs 600 W

Dense model (Qwen3.6-27B Q8), no offsets:

| | 600 W, no cap (stock) | 500 W, 2,900 cap |
|---|---|---|
| Long prompts (38k) | 3,782 tok/s @ 576 W | 3,497 tok/s @ 483 W (−7.5%, −16% power) |
| Generation | 76.2 tok/s @ 447 W | 76.5 tok/s @ 435 W (same) |
| 4 concurrent | 136 tok/s | 141 tok/s (same) |
| Peak temperature | 79 °C | 70 °C |

Only long-prompt processing ever needs more than 500 W. That's why boost mode raises the limit back to 600 W
and efficient mode stays at 500 W.

On the MoE model, boost at 600 W raised prompt processing from about 8,040 to about 8,880 tok/s compared with the 500 W / 2,400 MHz efficient mode.

## 5. Stability

| Test | Offsets | Result |
|---|---|---|
| MoE 20-min soak (generation, 60k prompts, 8-concurrent, idle gaps, 6 mode switches) | +1,000 / +6,000 | 115/115 outputs identical to stock, 0 ECC errors, peak 70 °C |
| Dense (Qwen3.8-27B) 10-min soak | +1,000 / +6,000 | 31/31 known-answer checks correct, 0 ECC errors, ~88–95 tok/s generation, ~3,460 tok/s prompts, peak 82–84 °C (before the custom fan curve) |
| Custom fan curve, same dense load | — | peak dropped from 84 °C to 76 °C |

## 6. Dense model speedup: Qwen3.8-27B (Q8), stock vs. +250 / +6,000

Measured 2026-12-03 with `tests/ab_offsets.py` under boost-mode conditions (600 W, 2,900 MHz cap), alternating
stock → overclock → stock → overclock so drift affects both equally. Each pass ran 3 single generations,
2 long prompts (~30k tokens) and one burst of 8 concurrent requests.

| | Stock (0 / 0) | +250 core / +6,000 mem | Change |
|---|---|---|---|
| **Generation** (1 request) | 92.1 tok/s @ 479 W | **103.4 tok/s** @ 471 W | **+12.3%** |
| **8 concurrent** | 237 tok/s @ 409 W | **275 tok/s** @ 407 W | **+16%** (noisy: 221–254 vs 260–291) |
| **Long prompts** (~30k) | 3,818 tok/s @ 578 W | 3,871 tok/s @ 552 W | +1.4% at **−4.5% power** |
| ECC errors | | 0 corrected / 0 uncorrected | |
| Peak temperature | 70 °C | 69 °C | |

Single-request generation was very consistent: both stock passes measured 92.1 tok/s, and the overclocked
passes measured 103.5 and 103.2 tok/s. As expected for a memory-bound dense model, the memory overclock gives a larger generation gain
here (+12%) than on the MoE model (+10%). Prompt processing is limited by the core and barely changes, but it
gets the same speed for about 26 W less because of the core undervolt.

## Reproducing

From WSL, with LM Studio's server on port 1234 and a model loaded:

```bash
cd tests
python3 -I sweep_cfg.py caps.json 2900,2400,1800   # core-cap sweep
python3 -I oc_sweep.py offsets.json                 # memory then core offset sweep
python3 -I soak_known.py 250 6000 10                # 10-min stability soak at +250 / +6000
python3 -I ab_offsets.py 250 6000 ab.json           # stock vs. overclock speedup on the loaded model (~10 min)
```

Your results will differ: every card overclocks differently, and speeds depend on the model and quantization.

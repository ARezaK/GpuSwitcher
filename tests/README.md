# GpuSwitcher tests

Run these from **WSL** (Ubuntu) with LM Studio's server running on port 1234 and a model loaded.
They use whichever model is currently loaded. None of them need admin: they change GPU settings
through `../config.json`, and the switcher applies the changes.

```bash
cd /mnt/c/path/to/GpuSwitcher/tests    # wherever you cloned the repo
```

## Is my overclock stable on this model? (most useful)

```bash
python3 -I soak_known.py 1000 6000 10    # core offset, memory offset, minutes
```

* Briefly drops to stock offsets to confirm the checks pass, then applies the given offsets and
  loops generation / 60k-token prompts / 8 concurrent requests, with two idle gaps.
* Each cycle checks known-answer completions (primes, Fibonacci, 14×14, ...) and ECC error counters.
* **PASS** leaves the offsets in `config.json`. **Any failure resets offsets to 0.**

`soak.py` is the stricter version: it requires byte-identical output. It works on models with
deterministic output (e.g. Qwen3.6-35B-A3B), but gives false failures on models whose output varies
slightly with LM Studio's batching and cache state (e.g. Qwen3.8-27B). If it fails, re-check with
`soak_known.py` before blaming the overclock.

## Benchmarks

```bash
python3 -I sweep_cfg.py out.json 2900,2400,1800   # speed/power at each core clock cap
python3 -I bench.py mylabel out.json                # one full benchmark at current settings
```

```bash
python3 -I ab_offsets.py 250 6000 ab.json           # how much faster is the overclock on this model? (~10 min)
```

`ab_offsets.py` alternates stock (0/0) and the given offsets twice each, under boost conditions (600 W,
2,900 MHz), and prints the % change in generation, long-prompt and 8-concurrent speed and power. It
restores `config.json` when it finishes.

`oc_sweep.py` steps through memory offsets (+1000…+6000) and then core offsets (+250…+1000).
It uses the strict byte-identical check, so the same caveat as `soak.py` applies. Run it with
`python3 -I oc_sweep.py out.json`.

All scripts restore `"mode": "auto"` when they finish. The sweep scripts also reset offsets to 0,
so afterwards set your chosen offsets in `config.json` (or run `soak_known.py`, which leaves them applied on a pass).

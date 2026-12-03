#!/usr/bin/env python3
"""Soak test for clock offsets in auto mode. Usage: soak.py <core> <mem> <minutes>
On pass: leaves offsets in config.json. On any failure/exception: resets offsets to 0."""
import os, sys, time, json, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oc_sweep as o
from bench import chat, nonce, long_prompt, GEN_PROMPT, Sampler

SHORT = ["Explain what a hash map is.", "Give three tips for writing clean Python.",
         "What causes the seasons on Earth?", "Summarize the plot of a heist movie you invent.",
         "Describe how TCP handshakes work.", "Write a haiku about GPUs, then explain it.",
         "List pros and cons of remote work.", "How does compound interest work?"]
core, mem, minutes = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
o.set_cfg(mode="auto")
print("stock offsets for baseline:", o.apply_offsets(0, 0), flush=True)
time.sleep(3)
base = o.check_hash()                      # baseline hash at stock offsets
assert base == o.check_hash(), "baseline not deterministic"
print("baseline hash", base, flush=True)
passed = False
try:
    print("apply:", o.apply_offsets(core, mem), flush=True)
    e0 = o.ecc(); s = Sampler(); T0 = time.time(); n = 0
    while time.time() - T0 < minutes * 60:
        n += 1
        el = (time.time() - T0) / 60
        if n in (8, 16):                                   # idle stretches -> efficient mode
            time.sleep(45); print(f"{el:5.1f}m idle 45s", flush=True)
        kind = n % 3
        if kind == 0:
            d = chat(nonce() + GEN_PROMPT, 1024); what = f"gen {d['stats']['tokens_per_second']:.0f} tok/s"
        elif kind == 1:
            d = chat(long_prompt(60000), 1)
            what = f"prefill {d['usage']['prompt_tokens'] / (d['stats'].get('time_to_first_token') or d['_wall']):.0f} tok/s"
        else:
            with cf.ThreadPoolExecutor(8) as ex:
                outs = list(ex.map(lambda q: chat(nonce() + q, 384), SHORT))
            what = f"conc8 {sum(x['usage']['completion_tokens'] for x in outs)} toks"
        h = o.check_hash(); e = o.ecc()
        w = s.window(time.time() - 60, time.time(), 30)
        print(f"{el:5.1f}m {what:22} hash {'OK ' if h == base else 'BAD'} ecc +{e[0]-e0[0]}/+{e[1]-e0[1]} "
              f"| {w.get('avg_w')}W {w.get('avg_sm_mhz')}MHz mem {w.get('avg_mem_mhz')} {w.get('max_temp_c')}C", flush=True)
        if h != base: raise RuntimeError(f"output mismatch {h} != {base}")
        if e != e0: raise RuntimeError(f"ECC errors {e} vs {e0}")
    s.stop(); passed = True
    print(f"PASS: {n} cycles, {minutes} min, offsets core +{core} / mem +{mem} left applied", flush=True)
finally:
    if not passed:
        o.set_cfg(mode="auto", core_offset_mhz=0, mem_offset_mhz=0)
        print("FAIL -> offsets reset to 0", flush=True)

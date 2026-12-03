#!/usr/bin/env python3
"""Measure the speedup from clock offsets on the currently loaded model: stock (0/0) vs. given offsets.
Usage: ab_offsets.py <core_offset> <mem_offset> <out.json> [rounds=2] [power_w=600] [cap_mhz=2900]

Runs in manual mode at a fixed power limit and core cap (default = boost mode: 600 W, 2,900 MHz),
alternating stock / overclocked (A B A B ...) so slow drift (temperature, caching) affects both equally.
Each pass: 3 x single generation, 2 x long-prompt processing (~30k tokens), 1 x 8 concurrent requests.
Always restores the original config.json at the end.
"""
import json, os, sys, time, statistics as st, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench
from bench import Sampler, chat, nonce, long_prompt, GEN_PROMPT
import oc_sweep as o   # set_cfg, apply_offsets, ecc, CFG

core, mem, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
rounds = int(sys.argv[4]) if len(sys.argv) > 4 else 2
power = int(sys.argv[5]) if len(sys.argv) > 5 else 600
cap = int(sys.argv[6]) if len(sys.argv) > 6 else 2900
print("model:", bench.MODEL, flush=True)

def one_pass(s):
    r = {}
    t0 = time.time(); ds = [chat(nonce() + GEN_PROMPT, 1024)["stats"]["tokens_per_second"] for _ in range(3)]
    w = s.window(t0, time.time()); r.update(gen=st.mean(ds), gen_w=w.get("avg_w"), gen_mhz=w.get("avg_sm_mhz"),
                                            mem_mhz=w.get("avg_mem_mhz"), temp=w.get("max_temp_c"))
    pf = []; t0 = time.time()
    for _ in range(2):
        d = chat(long_prompt(30000), 1)
        pf.append(d["usage"]["prompt_tokens"] / (d["stats"].get("time_to_first_token") or d["_wall"]))
    w = s.window(t0, time.time(), 30); r.update(prompt=st.mean(pf), prompt_w=w.get("avg_w"))
    t0 = time.time()
    with cf.ThreadPoolExecutor(8) as ex:
        outs = list(ex.map(lambda _: chat(nonce() + GEN_PROMPT, 512), range(8)))
    t1 = time.time()
    r.update(conc8=sum(x["usage"]["completion_tokens"] for x in outs) / (t1 - t0), conc8_w=s.window(t0, t1).get("avg_w"))
    return r

orig = json.load(open(o.CFG))
res = {"model": bench.MODEL, "core": core, "mem": mem, "power_w": power, "cap_mhz": cap, "passes": []}
s = Sampler()
try:
    o.set_cfg(mode="manual", manual_cap_mhz=cap, power_limit_w=power)
    time.sleep(3)
    chat(nonce() + "hi", 8)                                  # warm-up
    e0 = o.ecc()
    for rnd in range(rounds):
        for label, (c, m) in (("stock", (0, 0)), ("oc", (core, mem))):
            o.apply_offsets(c, m); time.sleep(2)
            r = one_pass(s); r["label"] = label; r["round"] = rnd + 1
            res["passes"].append(r)
            print(f"round {rnd+1} {label:5s} gen {r['gen']:6.1f} tok/s @ {r['gen_w']} W | "
                  f"prompt {r['prompt']:7.0f} tok/s @ {r['prompt_w']} W | conc8 {r['conc8']:6.1f} tok/s @ {r['conc8_w']} W | "
                  f"mem {r['mem_mhz']} MHz, max {r['temp']} C", flush=True)
    res["ecc_corrected_delta"], res["ecc_uncorrected_delta"] = [b - a for a, b in zip(e0, o.ecc())]
finally:
    s.stop()
    o.set_cfg(**{k: orig[k] for k in ("mode", "manual_cap_mhz", "power_limit_w")})
    o.apply_offsets(orig["core_offset_mhz"], orig["mem_offset_mhz"])
    print("restored config.json", flush=True)

summ = {}
for k in ("gen", "gen_w", "prompt", "prompt_w", "conc8", "conc8_w"):
    a = st.mean(p[k] for p in res["passes"] if p["label"] == "stock" and p[k] is not None)
    b = st.mean(p[k] for p in res["passes"] if p["label"] == "oc" and p[k] is not None)
    summ[k] = {"stock": round(a, 1), "oc": round(b, 1), "change_pct": round(100 * (b - a) / a, 1)}
res["summary"] = summ
json.dump(res, open(out, "w"), indent=1)
print(json.dumps(summ, indent=1)); print("ECC delta (corrected, uncorrected):", res["ecc_corrected_delta"], res["ecc_uncorrected_delta"])

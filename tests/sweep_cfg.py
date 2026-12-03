#!/usr/bin/env python3
"""Clock-cap sweep using the switcher's config.json manual mode (no UAC).
Usage: sweep_cfg.py <out.json> <cap1,cap2,...>
"""
import json, os, sys, time, subprocess, statistics as st, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench
from bench import Sampler, chat, nonce, long_prompt, GEN_PROMPT

DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo root (parent of tests/)
CFG, LOG = f"{DIR}/config.json", f"{DIR}/switcher.log"
SHORT = ["Explain what a hash map is.", "Give three tips for writing clean Python.",
         "What causes the seasons on Earth?", "Summarize the plot of a heist movie you invent.",
         "Describe how TCP handshakes work.", "Write a haiku about GPUs, then explain it.",
         "List pros and cons of remote work.", "How does compound interest work?"]

# use whichever model is loaded
models = json.load(__import__("urllib.request").request.urlopen(f"{bench.BASE}/api/v0/models"))["data"]
bench.MODEL = next(m["id"] for m in models if m.get("state") == "loaded" and m.get("type") != "embeddings")
print("model:", bench.MODEL, flush=True)

def set_cfg(**kw):
    c = json.load(open(CFG)); c.update(kw)
    json.dump(c, open(CFG, "w"), indent=2)

def wait_cap(cap):
    for _ in range(20):
        time.sleep(1)
        out = subprocess.run(["nvidia-smi.exe", "-q", "-d", "CLOCK"], capture_output=True, text=True).stdout
        log = open(LOG).read().splitlines()[-1]
        if f"gpuClkMax {cap}" in log:
            return
    sys.exit(f"switcher did not apply cap {cap}")

def timed(s, fn):
    t0 = time.time(); v = fn(); t1 = time.time()
    return v, t1 - t0, s.window(t0, t1, 30)

def run_cap(cap):
    s = Sampler(); time.sleep(1)
    chat(nonce() + "hi", 8)
    r = {"cap": cap, "decode1": [], "conc8": [], "prefill": []}
    for _ in range(2):
        d, w, p = timed(s, lambda: chat(nonce() + GEN_PROMPT, 1024))
        r["decode1"].append({"tok_s": d["stats"]["tokens_per_second"], **p})
    for _ in range(2):
        def go():
            with cf.ThreadPoolExecutor(8) as ex:
                return list(ex.map(lambda q: chat(nonce() + q, 384), SHORT))
        outs, w, p = timed(s, go)
        r["conc8"].append({"tok_s": sum(o["usage"]["completion_tokens"] for o in outs) / w, **p})
    for _ in range(2):
        d, w, p = timed(s, lambda: chat(long_prompt(60000), 1))
        ttft = d["stats"].get("time_to_first_token") or w
        r["prefill"].append({"tok_s": d["usage"]["prompt_tokens"] / ttft, **p})
    s.stop()
    return r

results = []
try:
    for cap in [int(c) for c in sys.argv[2].split(",")]:
        set_cfg(mode="manual", manual_cap_mhz=cap); wait_cap(cap); time.sleep(2)
        r = run_cap(cap); results.append(r)
        for k in ("decode1", "conc8", "prefill"):
            v = r[k]
            print(cap, k.ljust(8), " | ".join(f"{x['tok_s']:8.1f} tok/s {x.get('avg_w',0):4.0f}W avg{x.get('avg_sm_mhz',0):5}MHz" for x in v), flush=True)
finally:
    set_cfg(mode="auto")
    json.dump(results, open(sys.argv[1], "w"), indent=1)

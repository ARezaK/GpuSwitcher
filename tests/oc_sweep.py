#!/usr/bin/env python3
"""Step clock offsets via the switcher config; check correctness, ECC, speed at each step.
Usage: oc_sweep.py <out.json>
Tests run in manual mode at cap 2900 / 500W. Stops an axis at the first failure.
Always restores mode=auto with offsets 0 at the end.
"""
import json, os, sys, time, subprocess, hashlib, statistics as st, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench
from bench import Sampler, chat, nonce, long_prompt, GEN_PROMPT

DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo root (parent of tests/)
CFG, LOG = f"{DIR}/config.json", f"{DIR}/switcher.log"
models = json.load(urllib.request.urlopen(f"{bench.BASE}/api/v0/models"))["data"]
bench.MODEL = next(m["id"] for m in models if m.get("state") == "loaded" and m.get("type") != "embeddings")
print("model:", bench.MODEL, flush=True)

CHECK_PROMPT = ("List the first 40 prime numbers, then explain step by step how the Sieve of "
                "Eratosthenes finds them, then compute 12345 * 6789 showing your work.")

def set_cfg(**kw):
    c = json.load(open(CFG)); c.update(kw); json.dump(c, open(CFG, "w"), indent=2)

def smi(q):
    return subprocess.run(["nvidia-smi.exe", f"--query-gpu={q}", "--format=csv,noheader,nounits"],
                          capture_output=True, text=True).stdout.strip()

def ecc():
    c, u = smi("ecc.errors.corrected.volatile.total,ecc.errors.uncorrected.volatile.total").split(",")
    return int(c), int(u)

def apply_offsets(core, mem):
    c = json.load(open(CFG))
    if c.get("core_offset_mhz") == core and c.get("mem_offset_mhz") == mem:
        return "unchanged"   # switcher only logs/applies on change
    n = len(open(LOG).read().splitlines())
    set_cfg(core_offset_mhz=core, mem_offset_mhz=mem)
    for _ in range(20):
        time.sleep(1)
        new = open(LOG).read().splitlines()[n:]
        hit = [l for l in new if "offsets requested" in l]
        if hit:
            return hit[-1].split("-> ", 1)[1]
    raise RuntimeError("switcher did not apply offsets")

def check_hash():
    chat(CHECK_PROMPT, 8)                 # prime prompt cache so the hashed call always takes the cached path
    d = chat(CHECK_PROMPT, 800)           # fixed prompt, temp 0 -> should be byte-identical
    m = d["choices"][0]["message"]
    txt = (m.get("reasoning_content") or "") + "\n---\n" + (m.get("content") or "")
    assert d["usage"]["completion_tokens"] >= 700, "check reply too short to be meaningful"
    return hashlib.sha256(txt.encode()).hexdigest()[:16]

def perf(s):
    r = {}
    t0 = time.time(); ds = [chat(nonce() + GEN_PROMPT, 1024)["stats"]["tokens_per_second"] for _ in range(2)]
    r["decode"] = round(st.mean(ds), 1); r["decode_w"] = s.window(t0, time.time()).get("avg_w")
    r["decode_mhz"] = s.window(t0, time.time()).get("avg_sm_mhz")
    pf = []; t0 = time.time()
    for _ in range(2):
        d = chat(long_prompt(60000), 1)
        pf.append(d["usage"]["prompt_tokens"] / (d["stats"].get("time_to_first_token") or d["_wall"]))
    w = s.window(t0, time.time(), 30)
    r["prefill"] = round(st.mean(pf)); r["prefill_w"] = w.get("avg_w"); r["prefill_mhz"] = w.get("avg_sm_mhz")
    r["mem_mhz"] = w.get("avg_mem_mhz")
    return r

def step(core, mem, baseline_hash):
    applied = apply_offsets(core, mem); time.sleep(2)
    e0 = ecc(); s = Sampler(); time.sleep(1)
    try:
        h1 = check_hash(); p = perf(s); h2 = check_hash()
    except Exception as ex:
        s.stop(); return {"core": core, "mem": mem, "ok": False, "why": f"request failed: {ex}"}
    s.stop(); e1 = ecc()
    ok, why = True, ""
    if baseline_hash and (h1 != baseline_hash or h2 != baseline_hash): ok, why = False, f"output changed {h1}/{h2}"
    if e1 != e0: ok, why = False, f"ECC errors corrected {e1[0]-e0[0]} uncorrected {e1[1]-e0[1]}"
    r = {"core": core, "mem": mem, "ok": ok, "why": why, "hash": h1, "applied": applied, **p}
    print(json.dumps(r), flush=True)
    return r

def main():
  results = []
  try:
      set_cfg(mode="manual", manual_cap_mhz=2900); time.sleep(3)
      base = step(0, 0, None)
      hb = base["hash"]
      if check_hash() != hb: sys.exit("baseline output not deterministic; cannot use hash check")
      results.append(base)
      best_mem = 0
      for mem in (1000, 2000, 3000, 4000, 5000, 6000):
          r = step(0, mem, hb); results.append(r)
          if not r["ok"]: print("STOP mem axis:", r["why"], flush=True); break
          best_mem = mem
      for core in (250, 500, 750, 1000):
          r = step(core, best_mem, hb); results.append(r)
          if not r["ok"]: print("STOP core axis:", r["why"], flush=True); break
  finally:
      set_cfg(mode="auto", core_offset_mhz=0, mem_offset_mhz=0)
      json.dump(results, open(sys.argv[1], "w"), indent=1)
      print("restored auto mode, offsets 0", flush=True)

if __name__ == "__main__":
    main()

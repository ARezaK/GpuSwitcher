#!/usr/bin/env python3
"""Compare inference engines (e.g. LM Studio vs. Pennyroyal/SGLang) on the same OpenAI-compatible requests.
Only one engine can hold the GPU at a time, so run each engine separately, then compare:

  engine_compare.py run <label> <base_url> <model> <out.json>
  engine_compare.py compare <a.json> <b.json>

  e.g. engine_compare.py run lmstudio   http://<windows-ip>:1234 qwen/qwen3.8-27b lms.json
       engine_compare.py run pennyroyal http://localhost:8001      pennyroyal      penny.json

Speed is measured on the client from the token stream, identically for both engines:
  ttft      time to first streamed token (reasoning or content) = prompt processing time
  decode    completion_tokens / (time after first token)          = generation speed
Workloads model a single coding agent: writing new code, rewriting an existing file (where
speculative decoding usually shines), prose, long-prompt processing, a follow-up turn that
reuses a long cached prefix, and 4 concurrent requests. Each is repeated REPEATS times.
The GPU is pinned to boost conditions (600 W, 2,900 MHz cap) via config.json during the run
and restored afterwards, so both engines see identical GPU settings.
"""
import json, os, sys, time, random, statistics as st, threading, urllib.request, concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench import Sampler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config.json")
REPEATS = 3
SAMPLING = {"temperature": 0.6, "top_p": 0.95}   # Qwen's recommended thinking-mode sampling

def nonce():
    return f"[session {random.random():.12f}]\n"

def stream(base, model, messages, max_tokens):
    """One streamed chat request. Returns ttft, decode tok/s, token counts."""
    body = json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens, "stream": True,
                       "stream_options": {"include_usage": True}, **SAMPLING}).encode()
    req = urllib.request.Request(f"{base}/v1/chat/completions", body, {"Content-Type": "application/json"})
    t0 = time.time(); first = None; usage = None; chunks = 0
    with urllib.request.urlopen(req, timeout=1800) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            d = json.loads(data)
            if d.get("usage"):
                usage = d["usage"]
            for ch in d.get("choices", []):
                delta = ch.get("delta", {})
                if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                    chunks += 1
                    if first is None:
                        first = time.time()
    t1 = time.time()
    if first is None:
        first = t1
    ct = (usage or {}).get("completion_tokens") or chunks
    pt = (usage or {}).get("prompt_tokens")
    gen_time = t1 - first
    return {"ttft_s": round(first - t0, 3), "decode_tok_s": round(ct / gen_time, 1) if gen_time > 0 and ct > 1 else None,
            "completion_tokens": ct, "prompt_tokens": pt, "wall_s": round(t1 - t0, 2)}

FILLER = ("The history of computing spans mechanical calculators, vacuum tubes, transistors, "
          "integrated circuits and modern accelerators designed for parallel workloads. ")
CODE_NEW = ("Write a complete, production-quality Python module implementing a thread-safe LRU cache with "
            "TTL expiry, size-based eviction, hit/miss statistics and a decorator interface, plus pytest unit tests.")
PROSE = "Write a detailed, multi-section technical essay about how GPUs execute matrix multiplication."

def code_edit_prompt():
    src = open(os.path.join(ROOT, "gpu-switcher.ps1")).read()
    return ("Here is a PowerShell script:\n\n```powershell\n" + src + "\n```\n\n"
            "Return the complete script with one change: rename the function Update-Fans to Set-FanCurve everywhere. "
            "Output the whole file in one code block, unchanged apart from that rename.")

def set_cfg(**kw):
    c = json.load(open(CFG)); c.update(kw); json.dump(c, open(CFG, "w"), indent=2)

def run(label, base, model, out):
    random.seed()
    orig = json.load(open(CFG))
    s = Sampler()
    res = {"label": label, "base": base, "model": model, "sampling": SAMPLING, "tests": {}}
    def rec(name, r, t0):
        r.update({k: v for k, v in s.window(t0, time.time(), 20).items() if k in ("avg_w", "max_temp_c")})
        res["tests"].setdefault(name, []).append(r)
        print(f"{label:11s} {name:15s} " + " ".join(f"{k}={v}" for k, v in r.items()), flush=True)
    try:
        set_cfg(mode="manual", manual_cap_mhz=2900, power_limit_w=600); time.sleep(3)
        stream(base, model, [{"role": "user", "content": nonce() + "hi"}], 16)   # warm-up
        edit = code_edit_prompt()
        for i in range(REPEATS):
            for name, msg, n in (("code_new", CODE_NEW, 2048), ("code_edit", edit, 6000), ("prose", PROSE, 2048)):
                t0 = time.time(); rec(name, stream(base, model, [{"role": "user", "content": nonce() + msg}], n), t0)
        for size in (30000, 100000):
            for i in range(REPEATS):
                n = size // 22
                t0 = time.time()
                rec(f"prefill_{size//1000}k", stream(base, model, [{"role": "user", "content": nonce() + FILLER * n +
                    "\nSummarize the above in one sentence."}], 1), t0)
        for i in range(REPEATS):   # agent follow-up turn: same 60k prefix, new question -> prefix-cache reuse
            ctx = nonce() + FILLER * (60000 // 22)
            first = [{"role": "user", "content": ctx + "\nSummarize the above in one sentence."}]
            stream(base, model, first, 1)
            t0 = time.time()
            rec("followup_60k", stream(base, model, first + [{"role": "assistant", "content": "It is about computing history."},
                {"role": "user", "content": "Now list three key milestones mentioned."}], 1), t0)
        for i in range(REPEATS):
            t0 = time.time()
            with cf.ThreadPoolExecutor(4) as ex:
                outs = list(ex.map(lambda _: stream(base, model, [{"role": "user", "content": nonce() + CODE_NEW}], 1024), range(4)))
            w = time.time() - t0
            rec("concurrent4", {"agg_tok_s": round(sum(o["completion_tokens"] for o in outs) / w, 1), "wall_s": round(w, 1)}, t0)
    finally:
        s.stop()
        set_cfg(**{k: orig[k] for k in ("mode", "manual_cap_mhz", "power_limit_w")})
        print("restored config.json", flush=True)
    json.dump(res, open(out, "w"), indent=1)

def compare(a_path, b_path):
    A, B = json.load(open(a_path)), json.load(open(b_path))
    print(f"{'test':15s} {'metric':13s} {A['label']:>12s} {B['label']:>12s} {'change':>8s}")
    for name in A["tests"]:
        if name not in B["tests"]:
            continue
        metric = ("agg_tok_s" if name == "concurrent4" else "ttft_s" if name.startswith(("prefill", "followup")) else "decode_tok_s")
        a = st.median(x[metric] for x in A["tests"][name] if x.get(metric) is not None)
        b = st.median(x[metric] for x in B["tests"][name] if x.get(metric) is not None)
        ch = (a / b - 1) * 100 if metric == "ttft_s" else (b / a - 1) * 100    # positive = B better
        print(f"{name:15s} {metric:13s} {a:12.2f} {b:12.2f} {ch:+7.0f}%")

if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(*sys.argv[2:6])
    elif sys.argv[1] == "compare":
        compare(*sys.argv[2:4])

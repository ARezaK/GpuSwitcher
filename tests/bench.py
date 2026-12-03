#!/usr/bin/env python3
"""A/B GPU settings benchmark against LM Studio's local API.
Usage: bench.py <label> <outfile.json>
"""
import json, subprocess, sys, threading, time, random, statistics, urllib.request, concurrent.futures as cf

WINIP = subprocess.check_output("ip route | awk '/default/{print $3}'", shell=True, text=True).strip()
BASE = f"http://{WINIP}:1234"
MODEL = "qwen3.6-27b-fable-fusion-711-uncensored-heretic-nm-dau-neo-max-mtp"
REPEATS = 3

# ---------- power/clock sampler ----------
class Sampler:
    def __init__(self):
        self.samples, self._stop = [], threading.Event()
        self.proc = subprocess.Popen(
            ["nvidia-smi.exe", "--query-gpu=power.draw,clocks.sm,clocks.mem,temperature.gpu,utilization.gpu",
             "--format=csv,noheader,nounits", "-lms", "200"],
            stdout=subprocess.PIPE, text=True)
        threading.Thread(target=self._read, daemon=True).start()
    def _read(self):
        for line in self.proc.stdout:
            try:
                p, sm, mem, t, u = [float(x) for x in line.strip().split(",")]
                self.samples.append((time.time(), p, sm, mem, t, u))
            except ValueError:
                pass
    def window(self, t0, t1, min_util=50):
        s = [x for x in self.samples if t0 <= x[0] <= t1 and x[5] >= min_util]
        if not s:
            return {}
        return {"avg_w": round(statistics.mean(x[1] for x in s), 1),
                "peak_w": round(max(x[1] for x in s), 1),
                "avg_sm_mhz": round(statistics.mean(x[2] for x in s)),
                "max_sm_mhz": round(max(x[2] for x in s)),
                "avg_mem_mhz": round(statistics.mean(x[3] for x in s)),
                "max_temp_c": max(x[4] for x in s)}
    def stop(self):
        self.proc.terminate()

# ---------- requests ----------
def chat(prompt, max_tokens):
    body = json.dumps({"model": MODEL, "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": max_tokens, "temperature": 0.0, "stream": False}).encode()
    req = urllib.request.Request(f"{BASE}/api/v0/chat/completions", body, {"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.load(r)
    d["_wall"] = time.time() - t0
    return d

FILLER = ("The history of computing spans mechanical calculators, vacuum tubes, transistors, "
          "integrated circuits and modern accelerators designed for parallel workloads. ")

def nonce():  # unique prefix defeats prompt caching
    return f"[run {random.random():.12f}] "

def long_prompt(approx_tokens):
    n = approx_tokens // 22
    return nonce() + FILLER * n + "\nSummarize the above in one sentence."

GEN_PROMPT = "Write a detailed, multi-section technical essay about how GPUs execute matrix multiplication."

def run(label):
    random.seed()
    s = Sampler(); time.sleep(1)
    res = {"label": label, "prefill": [], "decode": [], "concurrent4": []}
    print(f"== {label}: warmup"); chat(nonce() + "hi", 8)

    for i in range(REPEATS):
        t0 = time.time(); d = chat(long_prompt(30000), 1); t1 = time.time()
        st = d.get("stats", {}); u = d.get("usage", {})
        ptoks = u.get("prompt_tokens", 0); ttft = st.get("time_to_first_token") or d["_wall"]
        r = {"prompt_tokens": ptoks, "ttft_s": round(ttft, 2), "prefill_tok_s": round(ptoks / ttft, 1), **s.window(t0, t1, 30)}
        res["prefill"].append(r); print("prefill", r)

    for i in range(REPEATS):
        t0 = time.time(); d = chat(nonce() + GEN_PROMPT, 1024); t1 = time.time()
        st = d.get("stats", {}); u = d.get("usage", {})
        r = {"gen_tokens": u.get("completion_tokens"), "decode_tok_s": round(st.get("tokens_per_second", 0), 2), **s.window(t0, t1)}
        res["decode"].append(r); print("decode", r)

    for i in range(REPEATS):
        t0 = time.time()
        with cf.ThreadPoolExecutor(4) as ex:
            outs = list(ex.map(lambda _: chat(nonce() + GEN_PROMPT, 512), range(4)))
        t1 = time.time()
        toks = sum(o["usage"]["completion_tokens"] for o in outs)
        r = {"total_tokens": toks, "wall_s": round(t1 - t0, 2), "agg_tok_s": round(toks / (t1 - t0), 1), **s.window(t0, t1)}
        res["concurrent4"].append(r); print("concurrent4", r)

    s.stop()
    return res

if __name__ == "__main__":
    out = run(sys.argv[1])
    json.dump(out, open(sys.argv[2], "w"), indent=1)

#!/usr/bin/env python3
"""Do several agents keep their conversation cached? N agents, each with a ~CTX-token conversation,
take 4 turns at the same time. Each turn sends the model's *real* reply (content + reasoning) back,
as a coding agent does, then a short new user message.

  multiagent_cache_test.py [agents=4] [ctx_tokens=100000] [base_url=http://localhost:8001] [model=pennyroyal]

Turn 1 is cold (full prompt processing). If caching works, turns 2-4 show time-to-first-token of a
second or two instead of tens of seconds.

Note: don't test caching with made-up assistant replies. Qwen3.8 is a hybrid (linear-attention)
model: the server can only resume from saved states at the end of a previous request, so a fake
reply forks the conversation where no state exists and everything is recomputed.
"""
import json, random, sys, time, urllib.request, concurrent.futures as cf

N = int(sys.argv[1]) if len(sys.argv) > 1 else 4
CTX = int(sys.argv[2]) if len(sys.argv) > 2 else 100000
BASE = sys.argv[3] if len(sys.argv) > 3 else "http://localhost:8001"
MODEL = sys.argv[4] if len(sys.argv) > 4 else "pennyroyal"
FILLER = ("The history of computing spans mechanical calculators, vacuum tubes, transistors, "
          "integrated circuits and modern accelerators designed for parallel workloads. ")

def call(msgs):
    body = json.dumps({"model": MODEL, "messages": msgs, "max_tokens": 300, "temperature": 0.6,
                       "stream": True}).encode()
    req = urllib.request.Request(BASE + "/v1/chat/completions", body, {"Content-Type": "application/json"})
    t0 = time.time(); first = None; content = ""; reasoning = ""
    with urllib.request.urlopen(req, timeout=1800) as r:
        for raw in r:
            line = raw.decode().strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            for ch in json.loads(line[5:]).get("choices", []):
                d = ch.get("delta", {})
                content += d.get("content") or ""
                reasoning += d.get("reasoning_content") or ""
                if first is None and (d.get("content") or d.get("reasoning_content")):
                    first = time.time()
    return round((first or time.time()) - t0, 2), content, reasoning

hist = [[{"role": "user", "content": f"[agent {a}: {random.random()}]\n" + FILLER * (CTX // 22) +
          "\nWhat is this text about?"}] for a in range(N)]

def turn(a, t):
    ttft, content, reasoning = call(hist[a])
    reply = {"role": "assistant", "content": content}
    if reasoning:
        reply["reasoning_content"] = reasoning
    hist[a] += [reply, {"role": "user", "content": f"Tool result {t}: ok. Next, name one more milestone."}]
    return ttft

for t in range(4):
    t0 = time.time()
    with cf.ThreadPoolExecutor(N) as ex:
        out = list(ex.map(lambda a: turn(a, t), range(N)))
    print(f"turn {t+1}: {N} agents x ~{CTX//1000}k, time to first token (s): {out} "
          f"(all done {time.time()-t0:.1f}s)", flush=True)

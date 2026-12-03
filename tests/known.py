"""Known-answer sanity checks via raw completions (no chat template, no thinking)."""
import json, urllib.request
import bench
CASES = [
    ("2, 3, 5, 7, 11, 13, 17, 19, 23, 29,", "31, 37, 41, 43, 47"),
    ("Monday, Tuesday, Wednesday,", "Thursday, Friday"),
    ("12 * 12 = 144\n13 * 13 = 169\n14 * 14 =", "196"),
    ("a b c d e f g h", "i j k l"),
    ("The capital of France is", "Paris"),
    ("1, 1, 2, 3, 5, 8, 13, 21,", "34, 55, 89"),
]
def complete(prompt, n=24):
    body = json.dumps({"model": bench.MODEL, "prompt": prompt, "max_tokens": n, "temperature": 0}).encode()
    req = urllib.request.Request(f"{bench.BASE}/v1/completions", body, {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["text"]
def check():
    """Returns list of failures (empty = all correct)."""
    bad = []
    for p, want in CASES:
        got = complete(p)
        if want not in got.replace("\n", " "):
            bad.append((p[-20:], want, got[:60]))
    return bad

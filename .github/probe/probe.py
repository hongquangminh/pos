"""Probe the review gateway: stream one request, report reasoning vs answer volume and timing."""
import json, os, sys, time, urllib.request

base, key = os.environ["BASE"].rstrip("/"), os.environ["KEY"]
model, effort, max_tokens = sys.argv[1], sys.argv[2], int(sys.argv[3])
prompt = open(".github/probe/prompt.txt", encoding="utf-8").read()
body = {"model": model, "stream": True, "stream_options": {"include_usage": True},
        "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens}
if effort != "default":
    body["reasoning_effort"] = effort
req = urllib.request.Request(base + "/chat/completions", json.dumps(body).encode(),
                             {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
t0 = time.time(); first = None; reasoning = content = 0; finish = usage = None
try:
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            line = line.decode().strip()
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            ch = json.loads(line[5:])
            usage = ch.get("usage") or usage
            for c in ch.get("choices") or []:
                d = c.get("delta") or {}
                if d.get("reasoning_content") or d.get("reasoning"):
                    reasoning += len(d.get("reasoning_content") or d.get("reasoning"))
                if d.get("content"):
                    first = first or time.time() - t0
                    content += len(d["content"])
                finish = c.get("finish_reason") or finish
            if time.time() - t0 > 280:
                finish = "client-timeout"; break
    err = ""
except Exception as e:
    err = f"{type(e).__name__}: {str(e)[:200]}"
print(f"{model} effort={effort} max={max_tokens}: {time.time()-t0:.0f}s first_content={first and round(first)}s "
      f"reasoning_chars={reasoning} content_chars={content} finish={finish} usage={usage} err={err}", flush=True)

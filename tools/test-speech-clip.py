#!/usr/bin/env python3
"""Clip-ending logic of claude-speech (cut-off detection, fade, pad) and the speech MCP server's protocol. Needs numpy: run with
the speech venv (~/.local/share/claude-speech/venv/bin/python); skips cleanly without it."""
import importlib.machinery, importlib.util, json, os, subprocess, sys
try:
    import numpy as np
except ImportError:
    print("SKIP: numpy not available"); sys.exit(0)
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ld = importlib.machinery.SourceFileLoader("cs", os.path.join(here, "server/bin/claude-speech"))
spec = importlib.util.spec_from_loader("cs", ld); cs = importlib.util.module_from_spec(spec); ld.exec_module(cs)
bad = 0
def ck(name, ok):
    global bad
    print(("PASS " if ok else "FAIL ") + name); bad += not ok
sr = 24000; t = np.arange(sr * 2) / sr
tone = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
decay = tone * np.exp(-3 * t).astype(np.float32) * np.linspace(1, 0.01, len(t)).astype(np.float32)
ck("a cut-off tone has a loud tail", cs.tail_ratio(tone, sr) > cs.ABRUPT)
ck("a tone that dies away has a quiet tail", cs.tail_ratio(decay, sr) < cs.ABRUPT)
ck("a very short clip is left alone", cs.tail_ratio(tone[:100], sr) == 0.0)
f = cs.finish_clip(tone, sr)
ck("finish adds 120 ms of silence", len(f) == len(tone) + int(sr * 0.12) and float(np.max(np.abs(f[-int(sr * 0.1):]))) == 0.0)
ck("finish fades the last 40 ms to nothing", abs(float(f[len(tone) - 1])) < 1e-3)
ck("finish leaves the body alone", np.allclose(f[:1000], tone[:1000]))
ck("finish does not change the input", float(np.max(np.abs(tone[-10:]))) > 0.0)
class K:
    def __init__(s): s.n = 0
    def create(s, text, voice, speed, lang):
        s.n += 1; return (tone if s.n == 1 else decay), sr
cs.log = lambda *a: None
k = K(); out, _ = cs.speak_best(k, "x", "af_heart", 1.0)
ck("an abrupt clip is retried and the cleaner one kept", k.n == 2 and cs.tail_ratio(out[:len(decay)], sr) < cs.ABRUPT)
k2 = K(); k2.create = lambda *a, **kw: (decay, sr); out, _ = cs.speak_best(k2, "x", "af_heart", 1.0)
ck("a clean clip is made once", len(out) == len(decay) + int(sr * 0.12))
r = subprocess.run([sys.executable, os.path.join(here, "server/bin/claude-speech-mcp")], input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n" + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "speak", "arguments": {"text": ""}}}) + "\n", capture_output=True, text=True, timeout=20)
l = [json.loads(x) for x in r.stdout.splitlines()]
ck("mcp lists speak and list_voices", {t["name"] for t in l[0]["result"]["tools"]} == {"speak", "list_voices"})
ck("mcp refuses empty text as a tool error", l[1]["result"].get("isError") is True)
ck("lock file names both Kokoro files", all(n in open(os.path.join(here, "server/speech-models.lock")).read() for n in ("kokoro-v1.0.onnx", "voices-v1.0.bin")))
sys.exit(1 if bad else 0)

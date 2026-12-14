#!/usr/bin/env python3
"""Run rows of postman/data/multilingual-conversations.json against the model.

Same request and checks as the Postman "2. Evaluation" folder: HTTP 200, non-empty,
finish_reason == stop, written in the expected script (>= 60% of letters), key facts
present (native digits and thousands separators normalised). Standard library only.
API key: env GEMMA3_API_KEY or ~/.gemma3-api-key (never printed).

  python scripts/multilingual_eval.py --ids hi-01,pa-01,ar-01 -o results.txt
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_RANGES = {
    "Latin": "A-Za-zÀ-ɏ",
    "Devanagari": "ऀ-ॿ",
    "Gurmukhi": "਀-੿",
    "Gujarati": "઀-૿",
    "Bengali": "ঀ-৿",
    "Tamil": "஀-௿",
    "Telugu": "ఀ-౿",
    "Arabic": "؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿",
    "Cyrillic": "Ѐ-ӿ",
    "Han": "㐀-䶿一-鿿",
    "Japanese": "぀-ヿ㐀-䶿一-鿿",
    "Hangul": "ᄀ-ᇿ㄰-㆏가-힯",
}
ANY_LETTER = re.compile("[" + "".join(SCRIPT_RANGES.values()) + "]")
DIGIT_ZEROS = [0x0660, 0x06F0, 0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0BE6, 0x0C66, 0xFF10]


def normalize_numbers(s):
    out = []
    for ch in str(s):
        c = ord(ch)
        for z in DIGIT_ZEROS:
            if z <= c <= z + 9:
                ch = str(c - z)
                break
        out.append(ch)
    return re.sub(r"(\d)[,.'٫٬   ](?=\d)", r"\1", "".join(out))


def read_key():
    k = os.environ.get("GEMMA3_API_KEY", "").strip()
    f = Path.home() / ".gemma3-api-key"
    if not k and f.exists():
        k = f.read_text(encoding="utf-8").strip()
    if not k:
        sys.exit("No API key: set GEMMA3_API_KEY or create ~/.gemma3-api-key")
    return k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", required=True, help="comma-separated row ids")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--base-url", default="http://localhost:8080")
    ap.add_argument("--model", default="local")
    ap.add_argument("--max-tokens", type=int, default=400)
    ap.add_argument("--temperature", type=float, default=0.2)
    a = ap.parse_args()

    coll = json.loads((ROOT / "postman/gemma3-summarization.postman_collection.json").read_text(encoding="utf-8"))
    system_tpl = next(v["value"] for v in coll["variable"] if v["key"] == "systemPrompt")
    rows = {r["id"]: r for r in json.loads((ROOT / "postman/data/multilingual-conversations.json").read_text(encoding="utf-8"))}
    key = read_key()

    lines, passed_all = [], 0
    ids = a.ids.split(",")
    for rid in ids:
        r = rows[rid]
        transcript = "\n".join(("Assistant" if t["role"] == "assistant" else "User") + ": " + t["text"] for t in r["conversation"])
        body = {"model": a.model, "temperature": a.temperature, "max_tokens": a.max_tokens, "seed": 42, "stream": False,
                "messages": [{"role": "system", "content": system_tpl.replace("<LANGUAGE>", r["summary_language"])},
                             {"role": "user", "content": "Conversation:\n" + transcript}]}
        req = urllib.request.Request(a.base_url.rstrip("/") + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=900) as resp:
            data = json.load(resp)
        secs = time.time() - t0
        ch = data["choices"][0]
        summary = (ch["message"].get("content") or "").strip()
        u = data.get("usage", {})
        rng = SCRIPT_RANGES.get(r["summary_script"])
        total = len(ANY_LETTER.findall(summary))
        ratio = (len(re.findall("[" + rng + "]", summary)) / total) if (rng and total) else 0.0
        missing = [f for f in r.get("key_facts", []) if normalize_numbers(f) not in normalize_numbers(summary)]
        checks = {"non-empty": len(summary) > 20, "not cut off": ch.get("finish_reason") == "stop",
                  f"{r['summary_script']} script": ratio >= 0.6, "key facts": not missing}
        ok = all(checks.values())
        passed_all += ok
        status = "PASS" if ok else "FAIL: " + ", ".join(k for k, v in checks.items() if not v)
        print(f"{rid}: {secs:.0f} s, {status}", flush=True)
        lines.append(f"{'=' * 78}\n{rid}  ({r['language']} -> {r['summary_language']})  {status}\n"
                     f"{secs:.0f} s | {u.get('prompt_tokens')} in / {u.get('completion_tokens')} out | "
                     f"script ratio {ratio:.2f} | missing facts: {', '.join(missing) or 'none'}\n{'-' * 78}\n"
                     f"{summary}\n\nReference (English gist): {r['english_gist']}\n")
        Path(a.output).write_text(f"Model: {a.model}\n{passed_all}/{len(ids)} passed so far\n\n" + "\n".join(lines), encoding="utf-8")
    print(f"{passed_all}/{len(ids)} passed. Saved: {a.output}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Static + om-emu verification for E125 v1.0.30 focus-safe firmware."""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402

EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
FW = ROOT / "firmware" / "E125_v1.0.30_FOCUS_SAFE.BIN"
BASE_FW = ROOT / "firmware" / "EM12_v1.0.15.BIN"
IB = 0x60021020
GATE = 0x635A2A
PORT = 18931


def sha(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def static_checks():
    raw = FW.read_bytes()
    base = BASE_FW.read_bytes()
    b0 = parse_blocks(raw)[0]
    body = descramble(b0["body"]) if b0["flags"] else b0["body"]
    b0b = parse_blocks(base)[0]
    body_base = descramble(b0b["body"]) if b0b["flags"] else b0b["body"]
    assert body[GATE:GATE + 2] == bytes.fromhex("c904"), body[GATE:GATE+2].hex()
    assert body_base[GATE:GATE + 2] == bytes.fromhex("cbcb")
    diffs = [i for i, (x, y) in enumerate(zip(body, body_base)) if x != y]
    assert diffs == [GATE, GATE + 1], [hex(i) for i in diffs[:10]]
    h = bytearray(b0["head"])
    h[0x1C:0x20] = b"\x00" * 4
    total = (sum32(bytes(h)) + sum32(body) + sum32(b0["tail"])) & 0xFFFFFFFF
    assert total == 0, f"checksum {total:08X}"
    names = body[0x12C58A4 + 0x200: 0x12C58A4 + 0x239]
    assert b"Astia" in names and b"Portra 400" in names, names
    print(f"STATIC OK: gate c904, body diff 2B, checksum 0, SHA {sha(raw)}")
    return True


def api(base, obj, token, timeout=90):
    req = urllib.request.Request(
        base + "/api/debug", data=json.dumps(obj).encode(),
        headers={"Content-Type": "application/json", "x-token": token})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def emu_checks():
    out = ROOT / "_verify" / "focus_safe"
    out.mkdir(parents=True, exist_ok=True)
    args = ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
            "--no-browser", "--debug-api", "--port", str(PORT),
            "--main", str(FW), "--out", str(out)]
    proc = subprocess.Popen(args, cwd=str(EMU), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    token = None
    lines = []
    t0 = time.time()
    while time.time() - t0 < 300:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        lines.append(line)
        m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
        if m:
            token = m.group(2)
            break
    if not token:
        print("EMU FAIL: session did not start")
        for line in lines[-20:]:
            print("  ", line.rstrip())
        proc.terminate()
        return False
    base = f"http://127.0.0.1:{PORT}"
    t0 = time.time()
    state = None
    while time.time() - t0 < 180:
        try:
            state = api(base, {"op": "state"}, token)
        except Exception:
            time.sleep(3)
            continue
        if state.get("state") == "running":
            break
        time.sleep(4)
    ok = state is not None and state.get("state") == "running"
    print("EMU state:", (state or {}).get("state"))
    fails = []
    if not ok:
        fails.append("did not reach running")
    else:
        stats = api(base, {"op": "stats"}, token)
        print("EMU stats:", json.dumps(stats, ensure_ascii=False)[:500])
        sites = {
            "gate": (IB + GATE, "c904"),
            "call": (IB + 0x3CB893, "dc11a0ef00"),
            "count": (IB + 0x4BC710, "0b"),
        }
        for name, (va, want) in sites.items():
            got = (api(base, {"op": "read", "addr": va, "size": 16}, token).get("hex") or "")
            good = got.startswith(want)
            print(f"  {'OK ' if good else 'BAD'} {name} @0x{va:08X}: {got[:32]}")
            if not good:
                fails.append(f"{name}: want {want}, got {got}")
    proc.terminate()
    time.sleep(1)
    if fails:
        for f in fails:
            print("  -", f)
        return False
    print("EMU OK")
    return True


if __name__ == "__main__":
    ok = static_checks()
    ck = EMU / "bin" / "play.mjs"
    if ck.exists():
        ok = emu_checks() and ok
    else:
        print(f"EMU skipped: {ck} not found")
    raise SystemExit(0 if ok else 1)

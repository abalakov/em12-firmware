#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify v1.0.33 Q-LUT firmware: static patch check + emulator runtime readback."""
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
from extract_block0 import parse_blocks, descramble, scramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded, check_no_overlap  # noqa: E402

EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
FW = ROOT / "firmware/E125_v1.0.33_LUT8_QLUT.BIN"
PJ = ROOT / "patches/E125_v1.0.33_LUT8_QLUT.patch.json"
IB = 0x60021020
PORT = 19141


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def check(cond, msg):
    if not cond:
        raise SystemExit(f"FAIL: {msg}")
    print(f"  PASS {msg}")


def static_check():
    raw = FW.read_bytes()
    pj = json.loads(PJ.read_text())
    check(sha256(raw) == pj["output"]["sha256"], "firmware SHA matches patch manifest")

    blocks = parse_blocks(raw)
    b0 = blocks[0]
    h = bytearray(b0["head"]); h[0x1C:0x20] = b"\x00" * 4
    body = descramble(b0["body"]) if b0["flags"] else b0["body"]
    check((sum32(bytes(h)) + sum32(body) + sum32(b0["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum zero")

    base_raw = (ROOT / "firmware" / pj["base"]["file"]).read_bytes()
    check(sha256(base_raw) == pj["base"]["sha256"], "base firmware SHA matches manifest")
    bb = parse_blocks(base_raw)[0]
    base_body = descramble(bb["body"]) if bb["flags"] else bb["body"]

    ranges = load_ranges(bytes(body))
    spans = []
    for p in pj["patches"]:
        off = int(p["decoded_body_offset"], 16)
        after = bytes.fromhex(p["after"])
        before = bytes.fromhex(p["before"])
        check(base_body[off:off + len(before)] == before,
              f"patch @ {off:#x} before-byte match")
        check(body[off:off + len(after)] == after,
              f"patch @ {off:#x} after-byte match")
        spans.append((off, len(after), p["label"]))
    for off, n, label in spans:
        check(bool(check_loaded(ranges, off, n, label)), f"{label} in loaded range")
    check_no_overlap(spans)
    check(True, "no patch overlap")

    # H1 row from v1.0.32 retained
    k, sid, ptr, val = struct.unpack_from("<HHII", body, 0x122CF00 + 11 * 12)
    check((k, sid) == (1, 0x1B), "H1 Custom LUT row retained")
    # Q-LUT rows: kind=1, code preserved
    for off, want in [(0x128C264, 0x05A0), (0x128C390, 0x05A0), (0x128C5C4, 0x05A0)]:
        k, sid, ptr, val = struct.unpack_from("<HHII", body, off)
        check((k, val) == (1, want), f"Q-LUT row @{off:#x} kind=1 code preserved")


def runtime_check():
    out = ROOT / "_verify/qlut_verify"
    out.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(
        ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
         "--no-browser", "--debug-api", "--port", str(PORT),
         "--main", str(FW), "--out", str(out)],
        cwd=str(EMU), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1)
    tok = None
    t0 = time.time()
    while time.time() - t0 < 180:
        line = p.stdout.readline()
        if line:
            m = re.search(r'http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)', line)
            if m:
                tok = m.group(2)
                break
    if not tok:
        p.terminate()
        raise SystemExit("FAIL: no emulator token")
    time.sleep(10)
    base = f"http://127.0.0.1:{PORT}"

    def api(o):
        req = urllib.request.Request(base + "/api/debug", data=json.dumps(o).encode(),
                                     headers={"Content-Type": "application/json", "x-token": tok})
        return json.loads(urllib.request.urlopen(req, timeout=120).read())

    def read(addr, size):
        return bytes.fromhex(api({"op": "read", "addr": addr, "size": size}).get("hex", ""))

    expected = [
        (0x12C5E00, b"Q-LUT\x00"),
        (0x12C5E20, b"Custom LUT\x00"),
        (0x12C5E40, b"Press: Custom LUT on/off.\x00"),
    ]
    for off, want in expected:
        got = read(IB + off, len(want))
        check(got == want, f"runtime string @{off:#x} = {want!r}")

    stats = api({"op": "stats"}).get("stats", {})
    insns = stats.get("insns", 0)
    faults = stats.get("faults", stats.get("fault", 0))
    print(f"  emulator insns={insns} faults={faults}")
    check(faults == 0, "no emulator faults")
    check(insns > 50_000_000, "sufficient emulator run")
    p.terminate()


if __name__ == "__main__":
    print("== static ==")
    static_check()
    print("== runtime ==")
    runtime_check()
    print("ALL PASS")

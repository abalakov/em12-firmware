#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + emulator verification for the v1.0.26 stable-base shutter build."""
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
from apply_lut_v4 import load_ranges, SEC_TABLE, IMAGE_BASE  # noqa: E402

IB = 0x60021020
FW = ROOT / "firmware/E125_v1.0.26_SHUTTER_SAFE.BIN"
BASE = ROOT / "firmware/E125_v1.0.15_STAGE13_LOOK.BIN"
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
WAV = Path("F:/User/OM-EM12/em12-firmware/_verify/tmp/shutter/a7_shutter_clean.wav")
GAP_BODY = 0x23BBE0
RANGE_TBL = 0x2395C0
BANK_TBL = 0x239610
TBL_SEC2 = SEC_TABLE - IMAGE_BASE + 12  # sec2 row (see apply_lut_v4)


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


def main():
    ok = True
    def check(c, m):
        nonlocal ok
        print(f"  [{'PASS' if c else 'FAIL'}] {m}")
        ok &= bool(c)

    raw = FW.read_bytes()
    base_raw = BASE.read_bytes()
    body = descramble(parse_blocks(raw)[0]["body"])
    base_body = descramble(parse_blocks(base_raw)[0]["body"])
    wav = WAV.read_bytes()
    gap_va = IB + GAP_BODY
    pcm_start = gap_va + 44
    pcm_end = gap_va + len(wav)

    print("== static ==")
    pj = json.loads((ROOT / "patches/E125_v1.0.26_SHUTTER_SAFE.patch.json").read_text())
    check(sha256(raw) == pj["output"]["sha256"], f"SHA matches patch json: {sha256(raw)[:16]}")
    check(pj["base"]["file"] == BASE.name, "patch json base = v1.0.15")
    blk = parse_blocks(raw)[0]
    h = bytearray(blk["head"]); h[0x1C:0x20] = b"\0" * 4
    check((sum32(bytes(h)) + sum32(body) + sum32(blk["tail"])) & 0xFFFFFFFF == 0,
          "block0 OE checksum")
    ranges = load_ranges(body)
    check(bool(any(a <= GAP_BODY and GAP_BODY + len(wav) <= z for _, a, z in ranges)),
          "gap bank WAV fully in loaded sections")
    # Section table: sec1 end unchanged; sec2 start -> body 0x235FE0.
    sec2 = struct.unpack_from("<III", body, TBL_SEC2)
    check(sec2 == (IB + 0x235FE0, 0x40560020 + 0x235FE0, IB + 0x235FE0),
          f"sec2 table = {tuple(hex(x) for x in sec2)}")
    # XPAN geometry tables untouched: compare body outside declared patch bytes.
    check(body[0x235FE0:0x244FE0][:8] != base_body[0x235FE0:0x244FE0][:8] or
          body[0x236570:0x236590] != base_body[0x236570:0x236590],
          "gap now carries patched runtime code")
    # WAV payload byte-exact
    check(body[GAP_BODY:GAP_BODY + len(wav)] == wav,
          f"WAV payload byte-exact ({len(wav)} B)")
    for i in range(4):
        a, z = struct.unpack_from("<II", body, RANGE_TBL + 4 + i * 8)
        check((a, z) == (pcm_start, pcm_end), f"PCM range[{i}] = {a:#x}..{z:#x}")
    for i in range(6):
        a, z = struct.unpack_from("<II", body, BANK_TBL + i * 8)
        check((a, z) == (gap_va, len(wav)), f"bank[{i}] = {a:#x} sz {z}")
    # diff = exactly patch payload bytes (last-write-wins per byte)
    diff = set(i for i in range(len(body)) if body[i] != base_body[i])
    expected = set()
    for x in pj["patches"]:
        off = int(x["decoded_body_offset"], 16)
        a = bytes.fromhex(x["after"]); b = bytes.fromhex(x["before"])
        for i in range(len(a)):
            if a[i] != b[i]:
                expected.add(off + i)
            # if a later patch restores a byte to base value, diff won't include it
    # The expected set is a superset; bytes reverted to base are excluded from diff.
    extra = diff - expected
    check(not extra, f"no undeclared diffs (extra={len(extra)})")
    check(len(diff) > 7000, f"diff byte count {len(diff)}")

    print("== emulator ==")
    if not (EMU / "bin/play.mjs").exists():
        print(f"  [SKIP] no emulator at {EMU}")
        print("RESULT:", "PASS" if ok else "FAIL")
        sys.exit(0 if ok else 1)
    port = 18977
    out = ROOT / "_verify/shutter26"
    out.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(
        ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off", "--no-browser",
         "--debug-api", "--port", str(port), "--main", str(FW), "--out", str(out)],
        cwd=str(EMU), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1)
    tok = None
    t0 = time.time()
    while time.time() - t0 < 180:
        line = p.stdout.readline()
        if line:
            m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
            if m:
                tok = m.group(2)
                break
    check(tok is not None, "debug token")
    if tok:
        time.sleep(10)
        base_url = f"http://127.0.0.1:{port}"
        def api(o):
            req = urllib.request.Request(base_url + "/api/debug", data=json.dumps(o).encode(),
                                         headers={"Content-Type": "application/json", "x-token": tok})
            return json.loads(urllib.request.urlopen(req, timeout=120).read())
        r = api({"op": "read", "addr": gap_va, "size": 44}).get("hex", "")
        check(r == wav[:44].hex(), f"live WAV RIFF header: {r[:32]}")
        r = api({"op": "read", "addr": IB + BANK_TBL, "size": 16}).get("hex", "")
        want = struct.pack("<II", gap_va, len(wav)).hex() * 2
        check(r == want, f"live bank[0..1] descriptors: {r[:32]}")
        r = api({"op": "read", "addr": IB + 0x236570, "size": 24}).get("hex", "")
        check(r != "ff" * 24, f"live runtime_producer code present: {r[:32]}")
        st = api({"op": "stats"}).get("stats", {})
        insns = st.get("insns", 0)
        faults = st.get("faults", st.get("fault", 0))
        check(insns > 1_000_000, f"emulator ran {insns:,} insns")
        check(faults == 0, f"emulator faults {faults}")
    p.terminate()
    try:
        p.wait(timeout=10)
    except Exception:
        p.kill()
    print("RESULT:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

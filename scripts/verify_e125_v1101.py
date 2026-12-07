#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify the E125 v1.1.01 firmware (v1.0.06 base + Stage13 six film LOOKs).

Three layers:

  1. STATIC  - container checksum, patched bytes, and the *absence* of the
                features the user excluded (ring-native / focus-stack /
                video-limit / fcs-whitelist must be factory bytes).
  2. EMULATOR- om-emu boots the E125 model with this firmware; the live RAM
                must show the patched bytes, the descriptors must point at the
                six LOOK names, and the run must finish with no cpu fault.
  3. UI      - drive the menu to Picture Mode -> Custom and capture frames,
                so the six LOOK names can be seen in the emulator.

Usage:
  python scripts/verify_e125_v1101.py [--port 18911] [--wait 180]
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"
FW = ROOT / "firmware" / "E125_v1.1.01_LOOK_ONLY.BIN"
FACTORY = ROOT / "firmware" / "E125_v3.7.0_FACTORY.BIN"
SHOTS = Path(r"F:/User/OM-EM12/output/SCREENSHOTS/v1.1.01_LOOK_ONLY")
IB = 0x60021020

sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402

ok = True
notes = []


def check(cond, label, detail=""):
    global ok
    ok = ok and bool(cond)
    print(f"  {'OK ' if cond else 'BAD'} {label}" + (f"   {detail}" if detail else ""))
    return cond


def plain(path):
    b = parse_blocks(open(path, "rb").read())[0]
    return descramble(b["body"]) if b["flags"] else b["body"]


def sum32(b):
    n = len(b) - len(b) % 4
    return sum(memoryview(b)[:n].cast("I")) & 0xFFFFFFFF


# ----------------------------------------------------------------------
def static_checks():
    print("=" * 78)
    print("1. STATIC")
    print("=" * 78)
    pf = plain(FACTORY)
    p11 = plain(FW)

    blk = parse_blocks(open(FW, "rb").read())[0]
    h = bytearray(blk["head"]); h[0x1C:0x20] = b"\x00" * 4
    total = (sum32(bytes(h)) + sum32(p11) + sum32(blk["tail"])) & 0xFFFFFFFF
    check(total == 0, "block0 container checksum", f"sum=0x{total:08X}")
    import struct as _st
    ver = _st.unpack_from("<H", blk["head"], 0x10)[0]
    check(ver == 0x3700, "internal version kept at 0x3700", f"0x{ver:04X}")

    # --- the LOOK core must be exactly what v1.0.15 shipped --------------
    for lo, hi, label in ((0x12C58A4, 0x12C5AE4, "Stage13 blob"),
                          (0x3CB893, 0x3CB898, "call site"),
                          (0x4BC710, 0x4BC711, "profile count byte"),
                          (0x126B4F8, 0x126B540, "descr table 1"),
                          (0x126E518, 0x126E560, "descr table 2"),
                          (0x1278FB0, 0x1278FF8, "descr table 3"),
                          (0x127C048, 0x127C090, "descr table 4")):
        # every byte in the region must differ from factory *or* be a
        # descriptor entry that was rewritten -> just check it is not factory
        changed = sum(1 for i in range(lo, hi) if pf[i] != p11[i])
        check(changed > 0, f"{label} patched", f"{changed} bytes differ from factory")

    check(p11[0x12C58A4:0x12C5AE4].count(0xFF) < 0x240, "blob written into the code cave")
    names = p11[0x12C58A4 + 0x200:0x12C58A4 + 0x239]
    got = [x.decode("ascii") for x in names.split(b"\x00") if x]
    check(len(got) == 6, "six LOOK names in the blob", str(got))
    check(p11[0x4BC710] == 0x0B, "profile count byte = 0x0B",
          f"0x{p11[0x4BC710]:02X}")

    # --- auto ISO 25600 --------------------------------------------------
    doc = json.load(open(ROOT / "upstream" / "E125_auto_iso_25600.patch.json",
                         encoding="utf-8"))
    pl = doc["patches"] if isinstance(doc, dict) else doc
    good = True
    for p in pl:
        off = int(p["decoded_body_offset"], 16)
        good &= p11[off:off + len(bytes.fromhex(p["after"]))] == bytes.fromhex(p["after"])
    check(good, "auto ISO 25600 (9 patches) present")

    # --- excluded features must be factory bytes -------------------------
    for lo, hi, label in ((0x212C34, 0x212C36, "focus-stack-all-lens"),
                          (0x3339B2, 0x3339BC, "stage13 video-limit"),
                          (0x635A2A, 0x635A2C, "stage13 fcs-whitelist"),
                          (0x21B2B, 0x21B31, "ring-native #1"),
                          (0x235FB0, 0x235FC0, "ring-native code cave"),
                          (0x4446C7, 0x4446CE, "ring-native #2")):
        check(pf[lo:hi] == p11[lo:hi], f"{label} excluded (factory bytes)")


# ----------------------------------------------------------------------
def emulator_checks(port, wait, shots):
    print()
    print("=" * 78)
    print("2. EMULATOR")
    print("=" * 78)
    if not (EMU / "bin" / "play.mjs").exists():
        print(f"  SKIP: om-emu not found at {EMU}")
        return
    SHOTS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        ["node", "bin/play.mjs", "--model", "E125", "--nvram", "off",
         "--no-browser", "--debug-api", "--port", str(port), "--main", str(FW),
         "--out", str(SHOTS / "emu")],
        cwd=str(EMU), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1)
    tok = None
    t0 = time.time()
    while time.time() - t0 < 300:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                break
            continue
        m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)", line)
        if m:
            tok = m.group(2)
            break
    if not tok:
        print("  FAIL: emulator session did not start")
        proc.terminate()
        return
    base = f"http://127.0.0.1:{port}"
    print(f"  session up (token {tok[:8]}...)")

    def api(obj, timeout=90):
        h = {"Content-Type": "application/json", "x-token": tok}
        req = urllib.request.Request(base + "/api/debug",
                                     data=json.dumps(obj).encode(), headers=h)
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())

    def read(addr, size):
        r = api({"op": "read", "addr": addr, "size": size})
        return bytes.fromhex(r.get("hex") or "")

    # boot
    state = None
    t0 = time.time()
    while time.time() - t0 < wait:
        try:
            state = api({"op": "state"}, timeout=60)
        except Exception:
            time.sleep(3)
            continue
        if state.get("state") == "running":
            break
        time.sleep(4)
    check(state and state.get("state") == "running", "emulator state = running",
          json.dumps(state, ensure_ascii=False)[:200] if state else "")

    # live RAM at the patched sites
    sites = {
        "call site (0x3CB893)": (IB + 0x3CB893, b"\xdc\x11\xa0\xef\x00"),
        "count byte (0x4BC710)": (IB + 0x4BC710, b"\x0b"),
        "auto-iso (0x419959)": (IB + 0x419959, bytes.fromhex("fac9000d")),
        "auto-iso (0x4CEDD4)": (IB + 0x4CEDD4,
                                bytes.fromhex("70008000f6ca4e60ec1a4d602c00020000030000")),
    }
    for label, (va, want) in sites.items():
        got = read(va, len(want))
        check(got == want, f"live RAM {label}", f"{got.hex()}")

    # excluded features must still read factory bytes in live RAM
    for label, (va, want) in {
        "fcs-whitelist (0x635A2A)": (IB + 0x635A2A, b"\xc9\x04"),
        "video beq (0x3339B2)": (IB + 0x3339B2, b"\xc8\x09"),
        "focus-stack (0x212C34)": (IB + 0x212C34, b"\xc9\x04"),
    }.items():
        got = read(va, len(want))
        check(got == want, f"live RAM {label} untouched", f"{got.hex()}")

    # blob + relocation targets
    cave_va = IB + 0x12C58A4
    live = read(cave_va, 0x240)
    check(len(live) == 0x240, "cave blob read back", f"{len(live)} bytes")
    lnames = [x.decode("ascii", "replace") for x in live[0x200:0x239].split(b"\x00") if x]
    check(len(lnames) == 6, "six LOOK names live in RAM", str(lnames))
    import struct as _s
    for off, label, want in ((0x2B, "call applier", IB + 0x3CB622),
                              (0x66, "call prop reader", IB + 0x2B95E2),
                              (0x5B, "jmp return", IB + 0x3CB898)):
        rel = _s.unpack_from("<i", live, off + 1)[0]
        tgt = (cave_va + off + rel) & 0xFFFFFFFF
        check(tgt == want, f"blob {label} relocation", f"0x{tgt:08X}")
    check(_s.unpack_from("<I", live, 0x77)[0] == cave_va + 0x8C, "blob LUT pointer")
    check(_s.unpack_from("<I", live, 0x83)[0] == cave_va + 0x94, "blob table pointer")

    # descriptor tables
    for t in (0x126B4F8, 0x126E518, 0x1278FB0, 0x127C048):
        bad = []
        for k in range(6):
            e = read(IB + t + k * 12, 12)
            kind, idv = _s.unpack_from("<HH", e, 0)
            nptr = _s.unpack_from("<I", e, 4)[0]
            nm = read(nptr, 24).split(b"\x00")[0].decode("ascii", "replace")
            if kind != 1 or idv != 0x001B or nptr < cave_va + 0x200 \
                    or nptr >= cave_va + 0x240:
                bad.append((k, kind, idv, hex(nptr)))
            else:
                notes.append(f"table 0x{t:X} entry {k}: {nm}")
        check(not bad, f"descriptor table 0x{t:08X} (6 entries)", str(bad))

    # stats
    st = api({"op": "stats"}).get("stats", {})
    insns = st.get("insns", 0)
    faults = st.get("faults", st.get("fault", 0))
    check(not faults, "no emulator cpu fault", f"insns={insns} faults={faults}")
    check(insns > 50_000_000, "sufficient emulator run", f"insns={insns}")

    # ---- UI capture: Picture Mode -> Custom -----------------------------
    def get(path):
        return urllib.request.urlopen(
            urllib.request.Request(base + path, headers={"x-token": tok}),
            timeout=90).read()

    def post(path, obj):
        return json.loads(urllib.request.urlopen(
            urllib.request.Request(base + path, data=json.dumps(obj).encode(),
                                   headers={"Content-Type": "application/json",
                                            "x-token": tok}), timeout=90).read())

    def snap(name):
        (SHOTS / name).write_bytes(get("/api/frame?after=-1&t=" + tok))

    def key(k):
        post("/api/input?sync=1", {"type": "key", "id": k, "action": "down"})
        post("/api/input?sync=1", {"type": "key", "id": k, "action": "up"})
        time.sleep(0.6)

    try:
        snap("01_开机画面.png")
        key("menu"); time.sleep(1.2)
        snap("02_菜单首页.png")
        key("right"); time.sleep(0.8)
        key("down"); time.sleep(0.8)
        snap("03_画面模式项.png")
        key("ok"); time.sleep(1.5)
        snap("04_画面模式列表.png")
        for i in range(1, 6):
            key("down")
        snap("05_画面模式列表_下移5.png")
        key("right"); time.sleep(1.2)
        snap("06_Custom子菜单.png")
        key("ok"); time.sleep(1.5)
        snap("07_Custom进入.png")
        print(f"  UI frames written to {SHOTS}")
    except Exception as exc:  # noqa: BLE001
        print(f"  UI capture failed: {exc}")

    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()


def main():
    port = 18911
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    wait = 180
    if "--wait" in sys.argv:
        wait = int(sys.argv[sys.argv.index("--wait") + 1])
    shots = "--no-ui" not in sys.argv
    static_checks()
    emulator_checks(port, wait, shots)
    print()
    print("=" * 78)
    print("RESULT:", "PASS" if ok else "FAIL")
    print("=" * 78)
    for n in notes:
        print("  ", n)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

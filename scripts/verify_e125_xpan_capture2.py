#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify v1.0.23: static readback of the two capture-output tables + emulator run."""
import json, os, re, struct, subprocess, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from extract_block0 import parse_blocks, descramble  # noqa: E402
from apply_lut_v4 import load_ranges, check_loaded  # noqa: E402
IB = 0x60021020
FW = ROOT / "firmware/E125_v1.0.23_XPAN_CAPTURE2.BIN"
BASE = ROOT / "firmware/E125_v1.0.22_XPAN_CAPTURE.BIN"
S8, U32 = 0xB17458, 0xB96278
EMU = Path(os.environ.get("EMU_ROOT", str(ROOT.parent / "om-emu-main"))) / "emu"

def main():
    raw = FW.read_bytes(); body = descramble(parse_blocks(raw)[0]["body"])
    obody = descramble(parse_blocks(BASE.read_bytes())[0]["body"])
    ranges = load_ranges(body); ok = True
    def check(c, m):
        nonlocal ok
        print(f"  [{'PASS' if c else 'FAIL'}] {m}"); ok &= bool(c)
    print("== static ==")
    check(hashlib_sha(raw) == "3bb8ed974f30fc3e11c71f6a34be8b34ae17c55948eafc1841d74c904ea446db",
          f"sha {hashlib_sha(raw)}")
    w,h,id0,z = struct.unpack_from("<4H", body, S8)
    check((w,h,id0,z)==(5184,1920,7,0), f"stride8 id7 {w}x{h} id={id0}")
    w2,h2 = struct.unpack_from("<2I", body, U32)
    check((w2,h2)==(5184,1920), f"u32 mirror {w2}x{h2}")
    check(struct.unpack_from("<I",body,U32+8)[0]==7, "u32 mirror id7")
    for off,n,lbl in [(S8,8,"stride8"),(U32,8,"u32")]:
        check(bool(check_loaded(ranges,off,n,lbl)), f"{lbl} loaded")
    diffs=[i for i in range(len(body)) if body[i]!=obody[i]]
    exp=set()
    for off in (S8,U32):
        exp |= {off+i for i in range(8) if body[off+i]!=obody[off+i]}
    check(set(diffs)==exp and len(diffs)==8, f"diff bytes exactly the 8 changed value bytes (got {len(diffs)} @ {[hex(x) for x in diffs]})")
    blk=parse_blocks(raw)[0]
    ch=bytearray(blk["head"]); ch[0x1C:0x20]=b"\0"*4
    cb=descramble(blk["body"])
    tot=sum32(ch)+sum32(cb)+sum32(blk["tail"])
    check((tot&0xFFFFFFFF)==0, "OE checksum")
    print("== emulator ==")
    if not (EMU/"bin/play.mjs").exists():
        print(f"  [SKIP] no emulator at {EMU}"); print("RESULT:", "PASS" if ok else "FAIL"); return
    port=18960; out=ROOT/"_verify/capture23"; out.mkdir(parents=True,exist_ok=True)
    p=subprocess.Popen(["node","bin/play.mjs","--model","E125","--nvram","off","--no-browser",
        "--debug-api","--port",str(port),"--main",str(FW),"--out",str(out)],cwd=str(EMU),
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1)
    tok=None;t0=time.time()
    while time.time()-t0<180:
        l=p.stdout.readline()
        if l:
            m=re.search(r"http://127\.0\.0\.1:(\d+)/\?t=([\w\-]+)",l)
            if m: tok=m.group(2);break
    check(tok is not None,"debug token")
    if tok:
        time.sleep(8)
        base=f"http://127.0.0.1:{port}"
        def api(o):
            req=urllib.request.Request(base+"/api/debug",data=json.dumps(o).encode(),
                headers={"Content-Type":"application/json","x-token":tok})
            return json.loads(urllib.request.urlopen(req,timeout=60).read())
        r=api({"op":"read","addr":IB+S8,"size":8}).get("hex","")
        w,h,id0,z=struct.unpack_from("<4H",bytes.fromhex(r),0) if len(r)==16 else (0,0,0,0)
        check((w,h,id0)==(5184,1920,7),f"live stride8 id7 {w}x{h} id={id0} (hex {r})")
        r=api({"op":"read","addr":IB+U32,"size":8}).get("hex","")
        w2,h2=struct.unpack_from("<2I",bytes.fromhex(r),0) if len(r)==16 else (0,0)
        check((w2,h2)==(5184,1920),f"live u32 mirror {w2}x{h2} (hex {r})")
        st=api({"op":"stats"}).get("stats",{})
        insns=st.get("insns",0); faults=st.get("faults",st.get("fault",0))
        check(insns>1_000_000,f"emulator ran {insns:,} insns")
        check(faults==0,f"emulator faults {faults}")
    p.terminate()
    try: p.wait(timeout=10)
    except Exception: p.kill()
    print("RESULT:","PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)

def hashlib_sha(b):
    import hashlib; return hashlib.sha256(b).hexdigest()
def sum32(b):
    n=len(b)-len(b)%4; return sum(memoryview(b)[:n].cast("I"))&0xFFFFFFFF

if __name__=="__main__": main()

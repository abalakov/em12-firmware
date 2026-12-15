"""E125 only. Native MN10300 panel routing and 12-channel editor.
Offsets below are decoded block offsets. No boot range or NVRAM allocation.
"""
from build import Code,B,a,check,struct,regions
def word(x):return struct.pack('<I',x)
def jump(site,dest):return b'\xdc'+struct.pack('<i',dest-site)
class Asm(Code):
 def addr(self,opcode,x):self.h(opcode);self.buf+=word(B+x)
 def go(self,dest):self.buf+=jump(self.base+len(self.buf),dest)
 def callto(self,dest,regs=0,frame=4):
  self.buf+=b'\xdd'+struct.pack('<iBB',dest-self.base-len(self.buf),regs,frame)
PANEL=0x61fbd520-B
ROW=a['wheel']; CUR=ROW+24; ACTIVE=CUR+1
def install(d,w,slots,mode,mapping):
 check(mode==54,'PM54 only')
 def alloc(size,early=False):
  size=(size+3)&~3
  # Critical paths have to be available with sections 1 and 2 alone.
  candidates=[s for s in slots if s[1]>=size and (not early or s[0]+size<=0x55f7e0)]
  check(candidates,'no space in required section')
  s=min(candidates,key=lambda s:(s[0]<0x55f7e0,s[1]))
  p=s[0];s[0]+=size;s[1]-=size
  check(any(l<=p and p+size<=h for l,h,_ in regions(d)),'not loaded')
  return p
 def emit(fn,early=False):
  n=len(fn(Asm(0)).end())
  print(fn.__name__,n);p=alloc(n,early);code=fn(Asm(p)).end()
  check(len(code)==n,'length');w(p,code)
  return p
 def hook(site,expect,dest):
  old=bytes.fromhex(expect)
  check(len(old)>=5 and d[site:site+len(old)]==old,hex(site))
  w(site,jump(site,dest)+b'\xcb'*(len(old)-5))
 # Reserve an entire map in a released section-2 table, never in UI RAM.
 check(len(mapping)==64 and mapping[mode]==13,'wheel map')
 check(alloc(len(mapping),True)==a['map'],'section-2 profile map')
 a['wheel_only']=sum(mapping)==13
 if not a['wheel_only']:w(a['map'],mapping)
 check(d[CUR:CUR+2]==b'\xff'*2,'state')
 w(CUR,bytes(2))
 # Both SCP factories share this constructor. It fills 13 four-byte
 # entries at +0xc4 through +0xf7. Request the complete object, retaining
 # all ART flags and the original destructor. No change to unrelated objects.
 check(d[0xe366ba:0xe366be]==bytes.fromhex('fa c0 c4 00') and
       d[0xe366e6:0xe366e9]==bytes.fromhex('54 f3 50') and
       d[0xe366f1:0xe366f5]==bytes.fromhex('aa 0d c4 cd'),'SCP extent')
 size=0xc4+13*4
 for site,callsite in [(0xe3676a,0xe3677d),(0xe3679a,0xe367ae)]:
  check(d[site:site+4]==bytes.fromhex('2c f0 00 dd') and
        site+3+struct.unpack_from('<i',d,site+4)[0]==0xa6eb7b and
        d[callsite]==0xcd and callsite+struct.unpack_from('<h',d,callsite+1)[0]==0xe3656c,'SCP factory')
  w(site+1,struct.pack('<H',size))
 # Header of the super control panel. Only the new key needs a new result.
 hdr=alloc(8);w(hdr,word(mode)+word(0xcb))
 def title(c):
  c.h('a0 36');c.branch('c9','old')
  c.addr('fc cc',hdr);c.h('42 10 80 01');c.go(0xe48486)
  c.label('old');c.h('fc cc 14 fb 23 61');c.go(0xe48148)
  return c
 hook(0xe48142,'fc cc 14 fb 23 61',emit(title))
 def gate(site,load,yes,no):
  def fn(c):
   c.h(load+' a0 15');c.branch('c8','yes');c.h('a0 36');c.branch('c9','no')
   c.label('yes');c.go(yes);c.label('no');c.go(no);return c
  hook(site,load+' a0 15 '+('c8 ' if yes!=site+6 else 'c9 ')+('%02x'%(max(yes,no)-site-4)),emit(fn))
 gate(0xe9b46a,'58 08',0xe9b470,0xe9b4d1)
 gate(0xeb8be4,'58 b4',0xeb8bfd,0xeb8bea)
 # CC constructor receives current PM at (a3). Skip the write of 21 for PM54.
 def copy(c,src,dst):
  c.addr('fc dc',src);c.addr('fc dd',dst)
  c.h('70 61 f8 00 04 f8 11 04 f8 00 08 f8 11 08')
 backup=CUR+4
 check(d[backup:backup+12]==bytes([255])*12,'backup')
 w(backup,bytes(12))
 from native_color import profile
 sync=profile(d,w,emit,hook,copy)
 def init(c):
  c.h('04 77 a5 36');c.branch('c9','normal')
  c.h('85 01');c.addr('fc 86',ACTIVE);c.callto(a['load_saved'],0xf0,0x20);copy(c,ROW,backup);c.callto(sync,0xf0,0x20);c.go(0xe3316f)
  c.label('normal');c.h('04');c.addr('fc 86',ACTIVE)
  c.h('a0 05');c.branch('c8','cc')
  c.callto(0x8152a5);c.go(0xe33141)
  c.label('cc');c.go(0xe3314c);return c
 hook(0xe33136,'a0 05 c8 14 dd 6b 21 9e ff 00 04',emit(init))
 # Share the OEM directional events between arrow keys and both command dials.
 # A2 holds the original controller. D2 is saved by the prologue.
 def action(c):
  c.h('86');c.addr('fc ad',PANEL);c.h('fa c9 81 00');c.branch('c9','stock')
  c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','stock')
  c.addr('fc dd',CUR);c.h('f0 45 a5 0c');c.branch('c6','stock')
  c.h('fc c8 08 90 00 00');c.branch('c8','left')
  c.h('fc c8 0a 90 00 00');c.branch('c8','right')
  c.addr('fc dd',ROW);c.h('f1 65 82 f0 41 28 05 14 a0 0b');c.branch('c6','done')
  c.h('fc ca 04 90 00 00');c.branch('c8','inc')
  c.h('fc ca 06 90 00 00');c.branch('c9','stock')
  c.h('a0 00');c.branch('c8','done');c.h('28 ff');c.branch('ca','sat')
  c.label('inc');c.h('a0 0a');c.branch('c8','done');c.h('28 01')
  c.label('sat');c.h('28 fb f0 51');c.callto(a['sync_one'],0xf0,0x20);c.branch('ca','done')
  c.label('left');c.h('a5 00');c.branch('c9','minus');c.h('85 0c')
  c.label('minus');c.h('29 ff');c.branch('ca','cursor')
  c.label('right');c.h('29 01 a5 0c');c.branch('c9','cursor');c.h('04')
  c.label('cursor');c.h('f0 55')
  c.label('done');c.h('80 01 df 00 04')
  c.label('stock');c.h('89 00 df 00 04')
  return c
 edit=emit(action)
 for i in range(4):
  site=0xe6ab1e+40*i
  orig='92 f8 26 %02x f0 f1'%(44+4*i)
  def direction(c):
   c.h('92 42 00 f8 fe fc');c.callto(edit);c.h('f8 fe 04 a0 01');c.branch('c8','back')
   c.h('58 00 '+orig[3:])
   c.label('back');c.go(site+6);return c
  hook(site,orig,emit(direction))




 for p in [0xe49123,0xe4927e,0xe49339,0xe4fc4c,0xe4fd88,0xe4fe35]:
  def native(c):
   c.h(load+' a0 36');c.branch('c8','yes')
   c.h('a0 07');c.branch('c9','rest');c.label('yes');c.go(p+30)
   c.label('rest');c.go(p+6);return c
  load=d[p:p+2].hex();print(hex(p),load);hook(p,load+' a0 07 c8 1a',emit(native))
 # Both super control panel layouts suppress global saturation for mono.
 # PM54 should use the same empty cell, not a global saturation control.
 for site,delta in [(0xe49406,0x5e),(0xe4fef6,0x50)]:
  def saturation(c):
   c.h('58 10 a0 36');c.branch('c8','hidden')
   c.h('a0 03');c.branch('c9','ordinary')
   c.label('blank');c.go(site+4+delta)
   c.label('hidden');c.go(0xe4947c if site==0xe49406 else 0xe4ff50)
   c.label('ordinary');c.go(site+6);return c
  hook(site,'58 10 a0 03 c8 %02x'%delta,emit(saturation))
 # The disabled setting sentinel is not a writable SID. Skip the stock
 # subdial setter for this sentinel only while wheel mode is active.
 def skip_empty(c):
  c.h('fa cb d0 07');c.branch('c9','normal')
  c.h('fc a8 e8 3c 50 62 a0 0b');c.branch('c9','normal')
  c.go(0xe371e7)
  c.label('normal');c.callto(0x8152a5);c.go(0xe371dc);return c
 hook(0xe371d5,'dd d0 e0 9d ff 00 04',emit(skip_empty))
 # Native SCP resolves the user setting per PM. PM54 has no entry in stock ROM.
 # E142 Color Profile 1 uses properties F6CA:0 and F6DA:0. Preserve the other slots.
 for addr,op,reg,val in [(0xe37bb3,'5c 0c 2f d0 07','2e',907),(0xe37bda,'5c 0c 2e d0 07','2f',910)]:
  def binding(c):
   c.h('b5 36');c.branch('c9','old');c.h(reg);c.buf+=struct.pack('<H',val)
   c.label('old');c.h(op);c.go(addr+5);return c
  hook(addr,op,emit(binding))
 # Resolve the recalled bank using the same D0 (bank), D1 (source) and
 # A0 (SID) interface as Natural. Never substitute values from the old bank.
 def recall(c):
  for sid,off in [(910,0x18),(907,0x10)]:
   c.h('f1 dc 85 01 24');c.buf+=struct.pack('<H',sid)
   c.callto(0x2bbea6,0x80,8)
   # A partially initialized bank must not propagate an out-of-range setting.
   c.h('28 02 a0 05');c.branch('c4',str(sid));c.h('80 02')
   c.label(str(sid));c.h('28 fe 42 %02x'%off)
  c.go(0x2c415d);return c
 entry=0x604abcc8-B+4*mode
 check(d[entry:entry+4]==word(B+0x2c415d),'PM54 restore')
 w(entry,word(B+emit(recall,early=True)))
 # The saved profile setters do not have registered dependencies on E125.
 # Mirror just the dialled parameter via the normal absolute GUI setter.
 def mirror(c):
  c.h('fa cb 8b 03');c.branch('c8','sharp')
  c.h('fa cb 8e 03');c.branch('c9','stock')
  c.h('8f 08');c.branch('ca','put')
  c.label('sharp');c.h('8f 07')
  c.label('put');c.h('fc a8 e8 3c 50 62 a0 0b');c.branch('c9','stock')
  c.callto(0x8152a5);c.h('f0 08 f0 0a 8c 04 af 07');c.branch('c9','contrast')
  c.h('fc ad ce 41 50 62');c.branch('ca','set')
  c.label('contrast');c.h('fc ad d4 41 50 62')
  c.label('set');c.h('19 f1 e5 04 f0 f2')
  c.label('stock');c.h('5f 14 23 2c 73');c.go(0xe371ec);return c
 hook(0xe371e7,'5f 14 23 2c 73',emit(mirror))
 def commit(c):
  c.h('a0 05');c.branch('c8','skip')
  c.h('80 6f');c.callto(a['getter']);c.h('a0 36');c.branch('c8','skip')
  c.callto(0x8152a5);c.go(0xe6bcf9)
  c.label('skip');c.go(0xe6bd04);return c
 hook(0xe6bcee,'a0 05 c8 14 dd b3 95 9a ff 00 04',emit(commit))

 def ack(c):
  c.h('a0 05');c.branch('c8','skip')
  c.h('80 6f');c.callto(a['getter']);c.h('a0 36');c.branch('c8','skip')
  c.callto(0x8152a5);c.go(0xe6be94)
  c.label('skip');c.go(0xe6be9f);return c
 hook(0xe6be89,'a0 05 c8 14 dd 18 94 9a ff 00 04',emit(ack))
 from display import draw
 draw(alloc,emit,hook,w)

 def cancel(c):
  c.addr('fc a8',ACTIVE);c.h('a0 01');c.branch('c9','normal')
  c.h('43 00');copy(c,backup,ROW);c.h('f8 fe fc');c.callto(sync,0xf0,0x20);c.h('f8 fe 04 5c 00 95 36');c.branch('ca','set')
  c.label('normal');c.h('95 15')
  c.label('set');c.h('80 6f f0 0a 04');c.go(0xeb85e1);return c
 hook(0xeb85da,'80 6f f0 0a 04 95 15',emit(cancel))

 # Held OK triggers 0x903E. Clear saturation in both the working copy and native settings.
 def reset(c):
  c.h('58 04 fc c8 3e 90 00 00');c.branch('c9','orig')
  c.addr('fc ac',PANEL);c.h('fa c8 81 00');c.branch('c9','orig')
  c.addr('fc a8',ACTIVE);c.h('a0 01');c.branch('c9','orig')
  c.addr('fc dc',ROW);c.h('00 60 f8 10 04 f8 10 08');c.callto(sync,0xf0,0x20);c.h('5c 0c f8 10 04 9f 01');c.go(0xe6bd11)
  c.label('orig');c.h('f1 d0 28 78 42 08');c.go(0xe6bc9c);return c
 hook(0xe6bc96,'f1 d0 28 78 42 08',emit(reset))
 # INFO affordance on the picture-mode carousel.
 hint=alloc(60)
 w(hint,bytes(d[0x121a62c:0x121a65c])+word(mode)+bytes(d[0x121a654:0x121a65c]))
 for k in [0x121d3cc,0x121d400,0x121d434,0x121d468]:
  check(d[k:k+8]==word(B+0x121a62c)+word(4),'hint')
  w(k,word(B+hint)+word(5))
 # Keep the original RESET hint, tied to the editable row instead of the stock 617/618.
 def dirty(c):
  c.h('42 08');c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','stock')
  for pos in [0,4,8]:
   c.addr('fc a5',ROW+pos);c.h('a5 00');c.branch('c9','yes')
  c.go(0xe33426)
  c.label('stock');c.h('59 0c ad');c.branch('c9','yes');c.go(0xe3341b)
  c.label('yes');c.go(0xe33420);return c
 hook(0xe33414,'42 08 59 0c ad c9 07',emit(dirty))
 print([s[1] for s in slots])

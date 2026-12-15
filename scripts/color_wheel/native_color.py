"""E125 native Color 1 settings and graphics IPC. Offsets in decoded block 0."""
from wheel import B,ROW,CUR,ACTIVE,PANEL,a,check,struct
SAVED=925
LIVE=913
READY=ROW+26
PACKET=ROW+40
def profile(d,w,emit,hook,copy):
 from ep7_port import install
 install(d,emit,hook)
 for i,prop in [(111,0x9481),(907,0xf6ca),(910,0xf6da),(7,0x8119),(8,0x82a9)]:
  check(d[0x4d706c+4*i:0x4d7070+4*i]==struct.pack('<HH',prop,0),'sharp/contrast routing')
 for first,prop in [(SAVED,0xf6fa),(LIVE,0xf6ea)]:
  for j in range(12):
   p=0x4d706c+4*(first+j)
   check(d[p:p+4]==struct.pack('<HH',prop,j),'profile mapping')
 check(d[READY]==255 and d[PACKET:PACKET+16]==b'\xff'*16,'profile state')
 w(READY,b'\0');w(PACKET,bytes(16))
 def load(c):
  # Refresh per request so C1/C2/C3 recalls invalidate stale values.
  c.h('08 fc de f2 41 50 62');c.label('next')
  c.h('f0 62 18 22 02')
  c.h('28 05 a0 0b');c.branch('c4','valid');c.h('80 05')
  c.label('valid');c.h('28 fb');c.addr('fc dc',ROW);c.h('f4 48 48 aa 0c');c.branch('c9','next')
  c.h('df f0 20');return c
 if a['wheel_only']:
  # Use the otherwise unused tail of the ART overlay inside section 1.
  from wheel import Asm
  read=a['tail'];code=load(Asm(read)).end()
  check(read+len(code)<=a['post'] and d[read:read+len(code)]==b'\xff'*len(code),'load slot')
  w(read,code)
 else:
  read=emit(load,early=True)
 a['load_saved']=read
 def load_pm(c):
  c.h('f8 fe fc')
  c.h('80 6f');c.callto(a['getter']);c.h('a0 36');c.branch('c9','exit')

  # Keep an in-progress edit intact while the GUI commits its settings.
  c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','refresh')
  c.addr('fc ad',PANEL);c.h('fa c9 81 00');c.branch('c8','exit')
  c.label('refresh');c.callto(read,0xf0,0x20);c.h('80 36')
  c.label('exit');c.h('f8 fe 04 df 00 04');return c
 if not a['wheel_only']:a['load_pm']=emit(load_pm,early=True)
 def sync_one(c):
  # Cursor passed in D1. Use the same GUI virtual method as the stock panel.
  c.h('86');c.addr('fc dc',ROW);c.h('f4 08 10 83')
  for i in [SAVED,LIVE]:
   c.h('88 fa c0');c.buf+=struct.pack('<H',i)
   c.callto(a['getter']);c.h('ac');c.branch('c8',str(i))
   c.callto(0x8152a5);c.h('f0 08 88 fa c0');c.buf+=struct.pack('<H',i)
   c.h('f0 0a 04 f1 ed f0 f2')
   c.label(str(i))
  c.h('df f0 20');return c
 one=emit(sync_one);a['sync_one']=one
 def sync(c):
  c.h('08');c.label('next');c.h('89');c.callto(one,0xf0,0x20)
  c.h('48 aa 0c');c.branch('c9','next');c.h('df f0 20');return c
 # Native type 5 accepts twelve signed bytes and a 1-based sector number.
 # The GPU dispatcher accepts draw 11 only in context 3 (start 10, end 12).
 # Select the existing type 5 constructor so resources and teardown follow it.
 def start(c):
  c.addr('fc a8',ACTIVE);c.h('a0 01');c.branch('c9','cc')
  c.addr('fc ac',PANEL);c.h('fa c8 81 00');c.branch('c9','cc')
  c.go(0x7ba599)
  c.label('cc');c.h('24 a8 01 f1 7c');c.go(0x7ba54f);return c
 hook(0x7ba54a,'24 a8 01 f1 7c',emit(start))
 def make(c):
  c.h('a0 05');c.branch('c9','done')
  c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','done')
  c.addr('fc a9',CUR);c.h('a5 0c');c.branch('c6','done')
  copy(c,ROW,PACKET)
  c.addr('fc a9',CUR);c.h('29 01');c.addr('fc 86',PACKET+12)
  c.addr('fc dc',PACKET);c.h('80 05')
  c.label('done');c.h('df 00 04');return c
 convert=emit(make)
 def draw(c):
  c.h('a0 08');c.branch('c8','other')
  c.h('a0 05');c.branch('c9','unknown')
  c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','unknown')
  c.addr('fc a9',CUR);c.h('a5 0c');c.branch('c6','unknown')
  c.callto(convert);c.go(0x7bad0e)
  c.label('other');c.go(0x7bad13)
  c.label('unknown');c.go(0x7bb51f);return c
 hook(0x7bacca,'a0 08 c8 47 cc 51 08',emit(draw))
 def accept(c):
  c.h('a0 08');c.branch('c8','yes');c.h('a0 05');c.branch('c8','yes')
  c.go(0x7bb51f);c.label('yes');c.go(0x7bb2a8);return c
 hook(0x7bb2a1,'a0 08 c8 05 cc 7a 02',emit(accept))
 def update(c):
  c.h('f0 63 98');c.callto(convert);c.callto(0x2f527a,0xf0,0x40);c.go(0x959553);return c
 hook(0x959549,'f0 63 98 dd 2e bd 99 ff f0 40',emit(update))
 return emit(sync)

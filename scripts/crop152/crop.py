"""E125 1.5.1 Alpha, photo digital crop."""
from build8 import *

from struct import pack
START=0x4b9c90
BASE8='f7f4111fcd7755d66cced276d795d29dcf708b5d366d9f82f0d2a8183ea2543e'
SID=34
P=START
ICON=P+4
def pt(p):return pack('<I',B+p)
class A(Asm):
 def call(self,p,m=0,n=4):self.buf+=b'\xdd'+pack('<iBB',p-self.base-len(self.buf),m,n)
 def abs(self,op,p):self.h(op);self.buf+=pt(p)
 def imm(self,op,v):self.h(op);self.buf+=pack('<I',v)
 def test(self,i):self.h('fa c8');self.buf+=pack('<H',i)
def make(raw,out):
 check(Path(out).suffix.lower()=='.bin','output BIN')
 check(sha(raw)==BASE8,'PM8 only')
 check(not Path(out).exists() and not Path(out).with_suffix('.json').exists(),'choose a new output stem')
 main,hashes=unpack(raw);d=bytearray(main);rs=regions(d)
 rec=[];ptr=START
 def put(p,x,old=None):
  if isinstance(x,str):x=bytes.fromhex(x)
  if isinstance(old,str):old=bytes.fromhex(old)
  n=len(x);orig=d[p:p+n]
  check(any(l<=p and p+n<=h for l,h,_ in rs) and (old==None or orig==old) and orig==main[p:p+n],hex(p))
  d[p:p+n]=x;rec.append(dict(at=hex(p),old=orig.hex(),new=x.hex()))
 def data(x):
  nonlocal ptr
  base=ptr;put(base,x);ptr+=(len(x)+3)&~3
  return base
 def emit(f):
  c=A(ptr);f(c);return data(c.end())
 def hook(p,old,f):
  n=len(bytes.fromhex(old));put(p,jump(p,emit(f))+b'\xcb'*(n-5),old)
 check(d[START:START+7744]==d[0x4b60d0:0x4b60d0+7744],'duplicate')
 put(0x4cd8ac,pt(0x4b60d0),pt(START))
 data(bytes(32))
 # Compact badge for the camera button list and its detail screen.
 caption=data(b'Crop\0')
 put(0x128c2d0,pack('<HHI',5,0,B+caption),'03 00 39 00 c8 cf 2a 61')
 for p in [0x126f184,0x127ccb4]:
  check(u(d,p-4)==34,'Fn action')
  put(p,pack('<HH',4,0x16b),'03 00 39 00')
 # Native entries for Shooting menu 1. Keep SID 34 and original off strings.
 ratios=(120,140,160,180,200)
 strings=[data((str(v//100)+('.'+str(v//10%10) if v<200 else '')+'x').encode()+b'\0') for v in ratios]
 for t,b in [(0x122da0c,0x122d568),(0x122cc90,0x122c894)]:
  vv=data(d[b:b+12]+b''.join(pack('<IHHI',v,5,0,B+st) for v,st in zip(ratios,strings)))
  put(t,pack('<HHI',34,6,B+vv),pack('<HHI',34,2,B+b))
 def select(p,s,x):
  def cb(c):
   c.h('a0 22');c.branch('c9','o');c.h(x);c.branch('ca','d')
   c.label('o');c.h(s);c.label('d');c.go(p+len(bytes.fromhex(s)))
  hook(p,s,cb)
 select(0xe2958f,'f0 04 f8 25 18 f0 f1','80 06')
 nums=data(pack('<6I',0,*ratios))
 def options(c):
  c.h('a0 22');c.branch('c9','orig')
  c.h('88 54');c.abs('fc dd',nums);c.h('f3 01');c.go(0xe296ee)
  c.label('orig');c.h('f8 2a 1c f1 dd 95 00 f0 f2');c.go(0xe296ee)
 hook(0xe296e5,'f8 2a 1c f1 dd 95 00 f0 f2',options)
 def valid(c):
  c.h('a0 22');c.branch('c9','orig');c.h('a5 00');c.branch('c8','orig');c.h('85 01')
  c.label('orig');c.h('f0 04 f8 25 24 f0 f1');c.go(0xe29768)
 hook(0xe29761,'f0 04 f8 25 24 f0 f1',valid)
 # Render current percentage only in the three menu consumers.
 def read(c):
  c.h('a0 22');c.branch('c9','orig')
  c.h('58 08')
  for ret in (0xe5a13b,0xe295cb,0xe2b18b):
   c.abs('fc c8',ret);c.branch('c8','menu')
  c.h('80 22')
  c.label('orig');c.call(0x8421eb,128,16);c.go(0x815744)
  c.label('menu');c.h('80 22');c.call(0x8421eb,128,16);c.h('a0 01');c.branch('c9','off')
  c.h('80 21');c.call(a['getter'])
  for v in ratios:c.test(v);c.branch('c8','ok')
  c.h('2c c8 00');c.branch('ca','ok')
  c.label('off');c.h('00')
  c.label('ok');c.go(0x815744)
 hook(0x81573d,'dd ae ca 02 00 80 10',read)
 # Pass only the original Boolean through the setting manager. Native callback
 # writes the percent via setting 33. Menu-only request lasts for this call.
 def commit(c):
  c.h('f3 95 f0 0a 04 a0 22');c.branch('c9','orig')
  c.h('f1 d5');c.abs('fc 85',P);c.h('04 b5 00');c.branch('c8','save')
  c.h('95 01')
  c.label('save');c.h('f0 f2')
  c.abs('fc a5',P);c.h('a5 00');c.branch('c8','done')
  c.h('80 22');c.call(a['getter']);c.h('a0 01');c.branch('c9','done')
  c.h('80 21');c.call(a['getter']);c.abs('fc a5',P);c.h('a1');c.branch('c8','done')
  c.abs('fc 85',P+12);c.h('80 21');c.call(0x2b95eb)
  c.label('done');c.h('00');c.abs('fc 81',P);c.go(0xe2b325)
  c.label('orig');c.h('f0 f2');c.go(0xe2b325)
 hook(0xe2b31e,'f3 95 f0 0a 04 f0 f2',commit)
 def setpercent(c):
  c.abs('fc a4',P)
  for v in ratios[:-1]:c.test(v);c.branch('c8','good')
  c.h('2c c8 00')
  c.label('good');c.abs('fc 81',P+12);c.h('81 80 21');c.go(0x2bfa91)
 hook(0x2bfa8c,'80 21 2d c8 00',setpercent)
 # Photo button action 0x1e. Only arm after the native permission checks.
 LAST,UP,TICK,ELAPSED=P+12,P+16,P+20,P+24
 def arm(c):
  c.h('58 20 28 01');c.abs('fc 81',UP)
  c.imm('fc a4',0x9890014c);c.abs('fc 81',TICK)
  c.go(0xd293c5)
 hook(0xd293be,'99 9c cd 3a 2d 30 18',arm)
 def release(c):
  c.call(0x76daa4,0xc0,0x10)
  c.h('a0 1e');c.branch('c8','zoom');c.go(0xd29618)
  c.label('zoom');c.abs('fc a4',UP);c.h('a3');c.branch('c9','end')
  c.h('00');c.abs('fc 81',UP)
  c.abs('fc a4',TICK);c.imm('fc a5',0x9890014c)
  c.h('f1 04');c.imm('fc e0',0x3fffffff);c.imm('fc c8',15000000);c.branch('c6','end')
  c.abs('fc 81',ELAPSED)
  c.h('99 5c 1c');c.call(0xd2c0fa,0x30,0x18)
  c.h('00');c.abs('fc 81',ELAPSED)
  c.label('end');c.go(0xd29621)
 hook(0xd29611,'dd 93 44 a4 ff c0 10',release)
 # d1 is the OEM toggle target. The press-only modal notification would swallow the next key on release.
 def press(c):
  c.abs('fc a4',ELAPSED);c.imm('fc c8',600000);c.branch('c6','long')
  c.h('a5 00');c.branch('c8','toggle')
  c.abs('fc a4',LAST);c.branch('ca','on')
  c.label('long');c.h('a5 00');c.branch('c8','active')
  c.abs('fc a4',LAST);c.branch('ca','step')
  c.label('active');c.h('80 21');c.call(a['getter']);c.h('04')
  c.label('step')
  for v in ratios[:-1]:c.test(v);c.branch('c8','next')
  c.h('80 64')
  c.label('next');c.h('28 14');c.abs('fc 81',LAST)
  c.h('a5 00');c.branch('c9','on')
  c.h('81 80 21');c.call(0x2b95eb);c.go(0xd2c17f)
  c.label('on');c.abs('fc 81',P);c.h('85 01')
  c.label('toggle');c.h('80 22');c.call(0xd19818,0xa0,0x14)
  c.h('00');c.abs('fc 81',P);c.go(0xd2c17f)
 hook(0xd2c169,'dd af d6 fe ff a0 14',press)
 # The factory indicator treats every non-100 value as x2.
 def badge(c):
  c.h('58 04')
  for v in ratios[:-1]:c.test(v);c.branch('c8','own')
  c.h('04');c.abs('fc 85',ICON);c.h('a0 64');c.branch('c8','hide');c.abs('fc 85',ICON+4);c.go(0xe7fe6e)
  c.label('own');c.abs('fc 81',ICON)
  # Tag the inactive native zoom descriptor so changes trigger repaint.
  c.test(120);c.branch('c8','one');c.test(160);c.branch('c8','one')
  c.h('80 02');c.branch('ca','tag')
  c.label('one');c.h('80 01')
  c.label('tag');c.h('f8 53 01')
  c.label('hide');c.go(0xe7fe7b)
 hook(0xe7fe68,'58 04 a0 64 c8 0f',badge)
 def osd(c):
  c.abs('fc ab',ICON);c.h('af 00');c.branch('c8','clear')
  c.h('fc ac 20 d5 fb 61 a0 0a');c.branch('c9','clear')
  c.abs('fc a4',STATE);c.h('fc c8 d0 02 e0 01');c.branch('c8','ok')
  c.h('fc c8 00 04 00 03');c.branch('c9','clear')
  c.label('ok');c.imm('fc cc',0x01010101);c.abs('fc 81',ICON+4);c.h('80 10');c.branch('ca','paint')
  c.label('clear');c.abs('fc dc',ICON+4);c.h('f4 18 a5 00');c.branch('c8','done')
  c.h('00 f4 48 0c 2c ff 00');c.branch('ca','paint')
  c.label('done');c.h('fc ac 20 d5 fb 61');c.go(0x121a0c6)
  def rect(x,y,w,h):
   c.h('80 01 42 0c 80');c.buf+=bytes([h]);c.h('42 04 2c');c.buf+=pack('<HBBBB',330+x,0x85,12+y,0x95,w)
   c.h('9c');c.callto(0xd57d11,0x5c)
  def color(v):c.h('80 %02x 42 08'%v)
  def draw(rs):
   for r in rs:rect(*r)
  c.label('paint');c.h('42 08');rect(0,0,38,29);c.h('af 00');c.branch('c8','done')
  color(4);rect(1,1,36,27)
  color(16)
  draw([(6,5,9,15),(4,7,12,11),(3,9,4,7),(13,17,5,4),(16,19,5,4),(18,21,5,4),(14,3,22,14)])
  color(4)
  draw([(7,8,6,9),(6,10,8,5),(15,7,2,2),(19,7,2,2),(17,9,2,3),(15,12,2,2),(19,12,2,2),(22,6,2,2),(23,5,2,10),(26,13,2,2)])
  # compact seven segment final digit
  for name,r,show in [('a',(29,5,6,2),(2,6,8)),('b',(33,6,2,4),(2,4,8)),('c',(33,10,2,5),(4,6,8)),('d',(29,13,6,2),(2,6,8)),('e',(29,10,2,4),(2,6,8)),('f',(29,5,2,5),(4,6,8)),('g',(29,9,6,2),(2,4,6,8))]:
   for digit in (2,4,6,8):
    if digit not in show:
     c.h('fa cb');c.buf+=pack('<H',100+10*digit);c.branch('c8',name)
   rect(*r);c.label(name)
  c.h('fc ac 20 d5 fb 61');c.go(0x121a0c6)
 hook(0x121a0c0,'fc ac 20 d5 fb 61',osd)
 check(ptr<=START+7744 and rs==regions(d),'room')
 fw=bytearray(raw);putblock(fw,0,d)
 p=len(d)+64;res=transpose(raw[p+32:p+32+u(raw,p+12)])
 labels=[]
 help_pos=[0x9ec092,0x9ef50a,0x9efd9c,0x9f0850,0x9f181c,0x9f183c,0x9f185c,0x9f4a78,0x9f5014,0x9f5034,0x9f5054,0x9f6b68]
 for pos,src,dst in [(k-4,'更改x1/x2。','短按开关长按切换') for k in help_pos]+[(0x9eae1e,'数码增距功能','数码裁切功能'),(0x9eb266,'拍摄数码放大照片。','按倍率裁切中心画面')]:
  n=2*len(src)
  check(res[pos:pos+n]==src.encode('utf-16le') and len(src)==len(dst),'text')
  res[pos:pos+n]=dst.encode('utf-16le')
  labels.append(dict(at=hex(pos),old=src,new=dst))
 putblock(fw,p,res)
 rd,h=unpack(fw);check(rd==d and h[2:]==hashes[2:] and h[1]==sha(res),'check')
 path=Path(out);path.write_bytes(fw);path.with_suffix('.json').write_text(json.dumps(dict(version='E125-Crop-C1',base=BASE8,labels=labels,sha256=sha(fw),blocks=h,changes=rec),indent=2))
 print(sha(fw),ptr-START)
if __name__=='__main__':make(Path(sys.argv[1]).read_bytes(),sys.argv[2])

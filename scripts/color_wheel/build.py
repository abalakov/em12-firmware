"""E125 1.5 experimental ART profile overlay. Host-only builder. Offsets are decoded Block 0."""

import hashlib,json,sys,struct,re
from pathlib import Path
if __name__=='__main__':sys.modules['build']=sys.modules[__name__]
root=Path(__file__).resolve().parent
cfg=json.loads((root/'E125.json').read_text(encoding='utf8'))
a={k:int(v,0) for k,v in cfg.items() if isinstance(v,str) and v.startswith('0x')}
B=a['image']
lanes=(1,3,0,2,6,4,7,5,11,10,9,8,13,14,12,15)
flip=bytes(range(255,-1,-1))
def sha(data):return hashlib.sha256(data).hexdigest()
def check(ok,why):
 if not ok:raise ValueError(why)
def transpose(d,encode=False):
 out=bytearray(len(d))
 check(len(d)%16==0,'alignment')
 for i,j in enumerate(lanes):
  if encode:i,j=j,i
  out[i::16]=d[j::16]
 return out.translate(flip)
def total(d):return sum(memoryview(d).cast('I'))&0xffffffff
def u(d,o):return struct.unpack_from('<I',d,o)[0]
def unpack(raw):
 off=0;blocks=[]
 while off<len(raw):
  n=u(raw,off+12);stop=off+n+64
  check(raw[off:off+4]==b'OE\x12\x50' and stop<=len(raw) and n>0,'E125 header')
  part=raw[off+32:stop-32]
  if any(raw[off+20:off+22]):part=transpose(part)
  check((total(raw[off:off+32])+total(part)+total(raw[stop-32:stop]))&0xffffffff==0,'OE checksum')
  blocks.append(sha(part))
  if not off:main=part
  off=stop
 check(len(blocks)==5,'five blocks required')
 return main,blocks
def regions(d):
 result=[]
 for i in range(9):
  p=u(d,0x6004354c-B+4*i)-B
  lo,src,copy=struct.unpack_from('<III',d,0x60027450-B+12*i)
  check(d[p:p+2]==b'\xfc\xcc' and lo==copy,'section format')
  hi=u(d,p+2)
  result.append((lo-B,hi-B,lo-src))
 check(len({x[2] for x in result})==1,'copy layout')
 return result
class Code:
 def __init__(self,base):self.base=base;self.buf=bytearray();self.refs=[];self.labels={}
 def h(self,s):self.buf.extend(bytes.fromhex(s))
 def label(self,k):self.labels[k]=len(self.buf)
 def branch(self,op,k):self.refs.append((len(self.buf),k));self.h(op+'00')
 def rel(self,k,target,skip=0):
  disp=a[target]+skip-self.base-len(self.buf)
  if k=='jump':self.buf.extend(b'\xdc'+struct.pack('<i',disp))
  elif k=='far':self.buf.extend(b'\xdd'+struct.pack('<i',disp)+b'\x00\x04')
  else:self.buf.extend(b'\xcd'+struct.pack('<h',disp)+b'\x00\x04')
 def end(self):
  for p,k in self.refs:self.buf[p+1]=struct.pack('b',self.labels[k]-p)[0]
  return bytes(self.buf)
def code():
 # The generic overlay is retained for development builds with ART rows.
 if a['wheel_only']:
  # The first copy section must suffice for the entire additional selector.
  # No SID callback, profile table, or GUI read on the normal cold path.
  from wheel import Asm,ACTIVE,PANEL,ROW
  c=Asm(a['select'])
  c.h('fc a8 e8 3c 50 62 a0 0b');c.branch('c9','stock')
  c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','reload')
  c.addr('fc ad',PANEL);c.h('fa c9 81 00');c.branch('c8','selected')
  c.label('reload');c.h('f8 fe fc');c.callto(a['load_saved'],0xf0,0x20);c.h('f8 fe 04')
  c.label('selected');c.addr('fc cc',ROW);c.h('df 00 04')
  c.label('stock');c.h('00 df 00 04')
  check(len(c.buf)<=a['pre']-a['select'],'selector overflow')
 else:
  c=Code(a['select'])
  c.h('f8 fe fc 80 6f');c.rel('far','load_pm');c.h('f8 fe 04 a0 40')
  c.branch('c6','none')
  c.h('fc dc');c.buf+=struct.pack('<I',B+a['map'])
  c.h('f4 00 a0 00');c.branch('c8','none')
  c.h('a0 0e');c.branch('c6','late')
  for name,sub in [('rows',1),('tail',14)]:
   if sub==14:c.label('late')
   c.h('28 %02x f9 00 18 fc c0'%(256-sub));c.buf+=struct.pack('<I',B+a[name])
   c.h('df 00 04')
  c.label('none');c.h('00 df 00 04')
 # Stage13 copies twelve saturation bytes at record+48. Supply a biased pointer only to this loop.
 p=Code(a['pre']);p.rel('call','select')
 # Extra 8 bytes in entry's local frame. Keep this request's selection at
 # entry SP - 4, away from the return-address slot used by the stock CALL.
 p.h('42 18 a0 00');p.branch('c9','art')
 p.rel('call','original');p.branch('ca','back')
 p.label('art');p.h('28 d0')
 p.label('back');p.rel('jump','pre_hook',5)
 # Re-enter with original SP-4. Fall through the stock 24-halfword copy for unmapped IDs.
 t=Code(a['post']);t.h('58 08 f8 fe 08 a0 00')
 t.branch('c9','art')
 t.rel('call','original');t.rel('jump','post_hook',5)
 t.label('art');t.h('f8 fe 04 f1 e1 21 0c f8 22 0c fa d0 b0 02 85 0c')
 t.label('loop')
 # Twelve pairs. Match Stage13 ordering. hue = -1000 * step, light = 25 * step.
 t.h('f0 41 f8 e0 0f 28 f8 fb 00 18 fc f8 70 12')
 t.h('f0 41 f8 c4 04 28 f8 f9 00 19 f8 70 16')
 t.h('21 01 20 18 29 ff');t.branch('c9','loop');t.rel('jump','exit')
 return dict(select=c.end(),pre=p.end(),post=t.end())
def recipe(s):
 check(type(s)==dict and not set(s)-{'sat','hue','light','tag'},'unknown profile field')
 check(isinstance(s.get('tag',''),str),'tag must be text')
 def read(k,limit):
  v=s[k]
  check(type(v)==list and len(v)==12 and all(type(i)==int and -limit<=i<=limit for i in v),'bad '+k)
  return v
 sat,h,l=read('sat',5),read('hue',7),read('light',7)
 order=[0,2,4,6,8,10,1,3,5,7,9,11]
 return struct.pack('<12b',*sat)+bytes((h[i]+8)+16*(l[i]+8) for i in order)
def label_fields(res):
 # Only entire strings in the English and Simplified Chinese pools. Keep original icons and variant suffixes.
 out=[]
 for lang,(lo,hi) in cfg['pools'].items():
  names=cfg['names'][lang]
  text=res[lo:hi].decode('utf-16le','surrogatepass')
  for m in re.finditer(r'(?<=\x00)(?:@A[0-9A-F]{3}@)?('+'|'.join(map(re.escape,names))+r')(?:@A07[012]@)?(?=\x00)',text):
   v=m.group(1);off=lo+2*m.start(1)
   check(res[off:off+len(v)*2]==v.encode('utf-16le'),'UTF16 pool')
   out.append(dict(lang=lang,slot=names.index(v),offset=off))
  check(len({v['slot'] for v in out if v['lang']==lang})==16,'missing ART name '+lang)
 return out
def putblock(out,start,plain):
 n=len(plain)
 out[start+32:start+32+n]=transpose(plain,True)
 struct.pack_into('<I',out,start+60+n,0)
 ck=(-total(out[start:start+32])-total(plain)-total(out[start+n+32:start+n+64]))&0xffffffff
 struct.pack_into('<I',out,start+60+n,ck)
def build(source,profiles,output,compare=None):
 raw=Path(source).read_bytes()
 check(sha(raw)==cfg['base'],'expected exact v1.4.8 XPAN8')
 d,blocks=unpack(raw);old=bytes(d);ranges=regions(d);changes=[]
 def put(key,val,expect=None):
  p=a[key];n=len(val)
  check(any(lo<=p and p+n<=hi for lo,hi,_ in ranges),'not loaded')
  check(not any(p<e['offset']+e['size'] and p+n>e['offset'] for e in changes),'overlap')
  check(d[p:p+n]==(expect if expect is not None else bytes([255])*n),'preimage '+key)
  changes.append(dict(key=key,offset=p,address=hex(B+p),size=n,before=d[p:p+n].hex(),after=val.hex()))
  d[p:p+n]=val
 rows=bytearray(384);mapping=bytearray(64)
 for i,mode in enumerate(cfg['modes']):
  check(u(d,0x4afb98+4*(10+i))==mode and u(d,0x4bc590+64*(10+i))==cfg['raw'][i],'D111 mismatch')
 long_movie=False
 wheel=None
 if isinstance(profiles,dict):
  check(set(profiles) in ({'wheel','art'},{'wheel','art','longMovie'}),'expected wheel and art')
  long_movie=profiles.get('longMovie',False)
  check(long_movie is False,'recording changes are excluded from Color SIM')
  wheel=profiles['wheel'];profiles=profiles['art']
 check(type(profiles)==list and len(profiles)==16,'16 rows')
 for i,s in enumerate(profiles):
  if s is None:continue
  rows[24*i:24*i+24]=recipe(s)
  mapping[cfg['modes'][i]]=i+1+(i>=12)
 check(u(d,0x4afb98+4*9)==cfg['creator'] and u(d,0x4bc590+64*9)==cfg['creatorRaw'],'wheel ID')
 check(type(wheel)==dict,'PM6 requires a wheel preset')
 if wheel is not None:
  check(wheel['sat']==[0]*12,'PM6 gets saturation from the body')
  check(not wheel.get('tag'),'wheel name fixed')
  mapping[cfg['wheelmode']]=13
 # A wheel is mandatory for this target.
 check(d[a['moviePatch']:a['moviePatch']+12]==bytes.fromhex(cfg['movieOrig']),'unexpected timer')
 active=any(mapping)
 if active:
  put('frameSize',b'\xe4',b'\xec') # 20 -> 28 local bytes
  put('wheel',recipe(wheel) if wheel is not None else bytes(24))

  if any(profiles):
   put('rows',rows[:288]);put('tail',rows[288:])
  for name,expected in [('pre','cd55000004'),('post','cd2b000004')]:
   k=name+'_hook';c=Code(a[k]);c.rel('jump',name);put(k,c.end(),bytes.fromhex(expected))
 check(d[0x4e9cfe:0x4e9d02]==struct.pack('<HH',5184,1920),'XPAN')
 from pm_tables import addmode,titles
 changes.extend(addmode(d,cfg['wheelmode'],cfg['wheelraw'],mapping=mapping))
 for key,val in code().items():put(key,val)
 spans=sorted((x['offset'],x['offset']+x['size']) for x in changes)
 check(all(x[1]<=y[0] for x,y in zip(spans,spans[1:])), 'PM overlap')
 delta=None
 if compare:
  before=Path(compare).read_bytes();check(sha(before)==cfg['compare'],'1.4.0 mismatch')
  base=unpack(before)[0]
  diff=[i for i,(x,y) in enumerate(zip(old,base)) if x!=y]
  check(len(diff)==306 and all(d[i]==old[i] for i in diff),'XPAN regression')
  delta=len(diff)
 check(active or d==old,'disabled hooks')
 out=bytearray(raw)
 putblock(out,0,d)
 start=len(d)+64
 size=u(raw,start+12)
 res=transpose(raw[start+32:start+32+size])
 names=titles(res)
 fields=label_fields(res)
 for f in fields:
  i=f['slot'];x=f['offset'];name=cfg['names'][f['lang']][i]
  tag=(profiles[i] or {}).get('tag','')
  if tag:
   check(re.fullmatch('[A-Z0-9 -]{1,7}',tag) and tag.strip(),'invalid tag')
   res[x:x+2*len(name)]=tag[:len(name)].ljust(len(name)).encode('utf-16le')
 putblock(out,start,res)
 rd,h=unpack(out)
 check(rd==d and h[1]==sha(res) and blocks[2:]==h[2:] and raw[start+size+64:]==out[start+size+64:],'roundtrip')
 check(active or out==raw,'disabled image mismatch')
 report=dict(version='1.5.0-pm6-r1',base=sha(raw),sha256=sha(out),blocks=h,unchanged_xpan_delta=delta,profiles=profiles,wheel=wheel,longMovie=long_movie,changes=changes,labels=fields,titles=names)
 output=Path(output)
 check(not output.exists() and not output.with_suffix('.json').exists(),'choose a new output name')
 output.write_bytes(out);output.with_suffix('.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
 print(output,sha(out),len(out))
if __name__=='__main__':
 build(sys.argv[1],json.loads(Path(sys.argv[2]).read_text(encoding='utf-8-sig')),sys.argv[3],sys.argv[4] if len(sys.argv)>4 else None)

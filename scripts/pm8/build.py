"""E125 PM7. All addresses in changes are decoded block-0 offsets."""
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
 def end(self):
  for p,k in self.refs:self.buf[p+1]=struct.pack('b',self.labels[k]-p)[0]
  return bytes(self.buf)
def putblock(out,start,plain):
 n=len(plain)
 out[start+32:start+32+n]=transpose(plain,True)
 struct.pack_into('<I',out,start+60+n,0)
 ck=(-total(out[start:start+32])-total(plain)-total(out[start+n+32:start+n+64]))&0xffffffff
 struct.pack_into('<I',out,start+60+n,ck)
NAME='E125-1.5.0-pm7-TEST'
def jump(p,dest):
 return b'\xdc'+struct.pack('<i',dest-p)
def icons():
 # End of layout selection. Preserve the half-press marker, display timers,
 # AF and exposure data. Only change the local GUI detail selector.
 c=Code(a['iconCode'])
 c.h('58 44 a0 00');c.branch('c9','old') # movie setting
 c.h('f1 ec 70 a0 04');c.branch('c9','old') # 4 = basic INFO
 c.h('5c 0c fa 00 14 0a a0 03');c.branch('c9','old') # normal photo layout
 c.h('00 fa 10 10 0a') # zero = show detailed icons
 c.label('old');c.h('f1 ec 70 a0 15') # replay original instructions
 c.buf+=jump(c.base+len(c.buf),a['iconHook']+5)
 return c.end()
def build(source,out):
 raw=Path(source).read_bytes()
 check(sha(raw)==cfg['base'],'Requires original v1.5.0-alpha ColorWheel PM6 R1')
 data,blocks=unpack(raw);d=bytearray(data);rs=regions(d);edits=[]
 def put(name,old,new):
  off=a[name];n=len(new)
  check(n==len(old) and d[off:off+n]==old,name+' signature')
  check(any(start<=off and off+n<=end for start,end,_ in rs),'unloaded patch')
  edits.append(dict(key=name,offset=off,size=n,before=old.hex(),after=new.hex()))
  d[off:off+n]=new
 seconds=cfg['movieSeconds']
 check(0xffffffff//600 < seconds <= 0x7fffffff//255,'duration arithmetic')
 # D0 has already been zero extended from 16 bits. Test modes 6,3,4
 # individually, then test 8/9 together with (D0 >> 1) == 4.
 put('moviePatch',bytes.fromhex('a006c814a003c810a008c80ca009c808a004c809ca0d2ccc06'),
     bytes.fromhex('a006c811a003c80da004c811f8c401a004c910fccc')+struct.pack('<I',seconds))
 check(d[0x3339b9:0x3339c1].hex()=='ca052c201c60ca2f','mode 4 and store')
 check(d[0xe73be7:0xe73bef].hex()=='c8465844a001c940' and
       d[0xe73bd5:0xe73be2].hex()=='8003ca08800bca04800e628a0a','icon continuation')
 code=icons()
 check(len(code)<=84 and d[a['iconCode']:a['iconCode']+84]==b'\xff'*84,'display slack')
 put('iconCode',b'\xff'*len(code),code)
 put('iconHook',bytes.fromhex('f1ec70a015'),jump(a['iconHook'],a['iconCode']))
 check(regions(d)==rs and d[:rs[0][0]]==data[:rs[0][0]],'boot')
 fw=bytearray(raw);putblock(fw,0,d)
 decoded,newblocks=unpack(fw)
 check(decoded==d and blocks[1:]==newblocks[1:] and fw[len(d)+64:]==raw[len(d)+64:],'roundtrip')
 report=dict(version='1.5.0-pm7',base=sha(raw),sha256=sha(fw),size=len(fw),blocks=newblocks,changes=edits,
             previousLimits={'3':1740,'4':7200,'6':1740,'8':1740,'9':1740},
             movieSeconds=seconds,unchangedMode4=7200,infoPage=4)
 out=Path(out);meta=out.with_suffix('.json')
 check(not out.exists() and not meta.exists(),'choose a new output')
 out.write_bytes(fw);meta.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
 print(out,report['sha256'],len(fw))
if __name__=='__main__':build(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else NAME+'.bin')

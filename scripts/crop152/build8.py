from build import *
NAME8='E125-1.5.0-pm8-TEST'
PM7='6f860ee5ca0a59e9d81fdea500c0360b15b3ce7ccabfb904e08e41b45375cc53'
HOOK=0xd587c8
CAVE=0x121a078
class Asm(Code):
 def go(self,target):self.buf.extend(jump(self.base+len(self.buf),target))
 def callto(self,target,frame):self.buf.extend(b'\xdd'+struct.pack('<iBB',target-self.base-len(self.buf),0xf0,frame))
def detail():
 c=Asm(a['iconCode'])
 c.h('58 58');addr(c,'fc 81',STATE) # display geometry, not the incoming movie flag
 c.h('58 44 a0 00');c.branch('c9','old')
 c.h('f1 ec 70 a0 04');c.branch('c9','custom')
 c.h('5c 0c fa 00 14 0a a0 03');c.branch('c8','show');c.branch('ca','old')
 c.label('custom');c.h('a0 14');c.branch('c9','old')
 c.h('5c 0c fa 00 14 0a a0 18');c.branch('c9','old')
 c.label('show');c.h('00 fa 10 10 0a')
 c.label('old');c.h('f1 ec 70 a0 15');c.go(a['iconHook']+5)
 return c.end()
# Volatile state in the RAM copy of the retired PM6 table. No NVRAM.
STATE=CAVE+0x1c0
def addr(c,op,p):
 c.h(op);c.buf+=struct.pack('<I',B+p)
def frame():
 # This entry runs just BEFORE GPI closes its display list. Drawing after
 # the close is rejected. Restore the incoming volatile registers as well.
 c=Asm(CAVE)
 c.h('f8 fe ec 42 04 46 08 43 0c 47 10')
 c.callto(CAVE+48,0x40)
 c.h('58 04 59 08 5c 0c 5d 10 f8 fe 14 00 42 1c 04 42 0c')
 c.go(HOOK+6)
 code=c.end()
 check(len(code)<=48,'frame bridge')
 c=Asm(CAVE+48)
 c.h('fc a8 9c 78 fa 61 a0 04');c.branch('c6','quit') # buffer 0..3
 c.h('82 54 fc dc d0 1e 46 62 f3 b0 bf 00');c.branch('c8','quit') # A3 plane
 c.h('fc ac 20 d5 fb 61 a0 0b');c.branch('c9','clear') # live movie panel
 c.h('fc a0 2c 5f fa 61 b0 00');c.branch('c8','clear')
 c.h('f8 00 10 a0 01');c.branch('c8','active')
 c.h('a0 02');c.branch('c9','clear')
 c.label('active');addr(c,'fc a4',STATE)
 c.h('85 01 fc c8 d0 02 e0 01');c.branch('c8','red')
 c.h('85 02 fc c8 00 04 00 03');c.branch('c9','clear')
 c.label('red');addr(c,'fc dc',STATE+4)
 c.h('f4 58 8f 51');c.branch('ca','paint') # remember tagged buffer, palette 81
 c.label('clear');addr(c,'fc dc',STATE+4)
 c.h('f4 18 a5 00');c.branch('c8','quit')
 c.h('00 f4 48 2f ff 00');c.branch('ca','paint') # clear once with transparent index
 c.label('quit');c.h('00 df f0 40')
 c.label('paint');c.h('2e d0 02 a5 02');c.branch('c9','lines');c.h('2e 80 02')
 c.label('lines')
 def rect(x,y,w,h):
  c.h('80 01 42 0c 4e 08') # SP[8] = D3
  c.buf+=struct.pack('<BH',0x2c,h);c.h('42 04')
  if x is None:c.h('88 28 fe')
  else:c.buf+=struct.pack('<BH',0x2c,x)
  c.buf+=struct.pack('<BH',0x2d,y)
  if w is None:c.h('f1 e9')
  else:c.buf+=struct.pack('<BH',0x25,w)
  c.h('9c');c.callto(0xd57d11,0x5c)
 rect(0,0,None,2);rect(0,478,None,2)
 rect(0,2,2,476);rect(None,2,2,476)
 c.h('00 df f0 40')
 code=code.ljust(48,b'\xcb')+c.end()
 check(len(code)<=STATE-CAVE,'state alignment')
 return code
def make(src,out):
 raw=Path(src).read_bytes()
 check(sha(raw)==PM7,'E125 PM7 image required')
 data,blocks=unpack(raw);d=bytearray(data);rs=regions(d);edits=[]
 def edit(key,p,old,new):
  if isinstance(old,str):old=bytes.fromhex(old)
  if isinstance(new,str):new=bytes.fromhex(new)
  n=len(new)
  check(n==len(old) and data[p:p+n]==old and d[p:p+n]==old,key+' input')
  check(any(lo<=p and p+n<=hi for lo,hi,_ in rs),'unloaded patch')
  edits.append(dict(key=key,offset=p,size=n,before=old.hex(),after=new.hex()))
  d[p:p+n]=new
 edit('moviePatch',0x3339a0,'a006c811a003c80da004c811f8c401a004c910fcccffff7f00ca052c201c',
      'a006c814a003c810a008c80ca009c808a004c804ca0dfcccffffffffcbcb')
 # On the no-timeout path the card is always the limiting factor.
 # Preserve the original +0x10 test and avoid multiplying the sentinel.
 edit('scale',0x333510,'5d20f0425a24fa058000f618a4c714f80110a000c938ca0b',
      '5d205a24aaffc812f042fa058000f618a4c710ca05cbcbcb')
 code=detail()
 check(len(code)<=84 and d[a['iconHook']:a['iconHook']+5]==jump(a['iconHook'],a['iconCode']),'icon route')
 edit('info',a['iconCode'],icons().ljust(84,b'\xff'),code.ljust(84,b'\xff'))
 check(d[0x4870c4:0x4870dc].hex()=='a105000000000000e4804a60010000000057476002000000','lens rule')
 edit('fisheye',0x488c34,'a005d007ec804a6008000000','a005d007fc804a6007000000')
 code=frame()
 check(CAVE+len(code)<=0x121a2a8 and u(d,0x121d3b8)!=B+0x1219ffc,'retired PM6 table')
 edit('osd',CAVE,data[CAVE:CAVE+len(code)],code)
 edit('state',STATE,data[STATE:STATE+8],bytes(8))
 edit('display',HOOK,'00421c04420c',jump(HOOK,CAVE)+b'\xcb')
 check(regions(d)==rs and d[:rs[0][0]]==data[:rs[0][0]],'boot')
 fw=bytearray(raw);putblock(fw,0,d)
 decoded,newblocks=unpack(fw)
 check(decoded==d and blocks[1:]==newblocks[1:] and fw[len(d)+64:]==raw[len(d)+64:],'roundtrip')
 report=dict(version='1.5.0-pm8',base=sha(raw),sha256=sha(fw),size=len(fw),blocks=newblocks,changes=edits,
             noTimeCapModes=[3,4,6,8,9],sentinel=0xffffffff,infoPages=[4,20])
 out=Path(out);meta=out.with_suffix('.json')
 check(not out.exists(),'choose a new output')
 if meta.exists():check(json.loads(meta.read_text(encoding='utf-8-sig'))==report,'mismatched manifest')
 else:meta.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
 out.write_bytes(fw)
 print(out,report['sha256'],len(fw))
if __name__=='__main__':make(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else NAME8+'.bin')

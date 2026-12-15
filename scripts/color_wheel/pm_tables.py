# E125 v1.4.8 only. Descriptor relocation for the independent menu item.
import re,struct
from build import B,check,u,regions
def addmode(d,mode,raw,text=0xac0,*,mapping):
 # Repack only retired, fixed-length ROM tables, like the OM-1 approach.
 # No changes to boot, RAM size or section boundaries. First collect rows,
 # then allocate in descending size order and rebind references in pass two.
 slots=[[p,n] for p,n in (
  (0x4bc590,1664),(0x4be890,5248),(0x4afb98,104),(0x4afdc8,328),
  (0x458b80,1352),(0x459370,164),(0x48a864,424),
  (0x12072e4,1340),(0x120c1c0,820),(0x12199cc,684),(0x1219ffc,684),
  (0x121a65c,816),(0x1271f10,2016),(0x127fa40,2016),(0x1220404,552),
  (0x12239e0,352),(0x1225c84,896),(0x122d13c,648),(0x12c0a38,656),
  (0x12c1010,328),(0x12c1b20,656),(0x12bfff8,328))]
 plan={}
 _pass(d[:],mode,raw,text,plan,True)
 for x in sorted(plan,key=len,reverse=True):
  size=len(x)
  candidates=[slot for slot in slots if slot[1]>=size and (plan[x]>=0x1000000 or slot[0]<0x1000000)]
  check(candidates,'cannot fit PM tables '+str(size))
  slot=min(candidates,key=lambda q:q[1])
  plan[x]=slot[0];slot[0]+=size;slot[1]-=size
 return _pass(d,mode,raw,text,plan,False,slots,mapping)

def _pass(d,mode,raw,text,plan,collect,slots=None,mapping=None):
 patches=[];memo={}
 def w(p,x):
  if d[p:p+len(x)]==x:return
  patches.append((hex(p),d[p:p+len(x)].hex(),x.hex()))
  d[p:p+len(x)]=x
 def wr(p,n,val):
  check(d[p]==n,hex(p));w(p,bytes([val]))
 def put(x,source):
  if collect:
   plan[x]=min(source,plan.get(x,source));return B+source
  memo[x]=plan[x]
  return plan[x]+B
 def ptr(p):return struct.pack('<I',p)
 def refs(off):
  return [m.start() for m in re.finditer(re.escape(ptr(B+off)),base)]
 def ins(p,n,step,x):
  check(len(x)==step,'size')
  return put(bytes(d[p:p+10*step])+x+bytes(d[p+10*step:p+n*step]),p)
 def table(p,n,step,x,sites):
  addr=ins(p,n,step,x)
  for site in sites:
   check(u(d,site)==B+p,hex(site));w(site,ptr(addr))
 base=bytes(d)
 # SID 111 uses families. SID 505 and 506 also enumerate ART variants.
 for desc,n in [(0x4cd998,26),(0x4cdba0,41),(0x4cdbb4,41)]:
  rec,val=u(d,desc+4)-B,u(d,desc+8)-B
  check(u(d,val+36)==21 and u(d,rec+576)==9 and u(d,desc+12)==64*n+(64<<16),'desc')
  w(desc+4,struct.pack('<IIH',ins(rec,n,64,ptr(raw)+bytes(60)),ins(val,n,4,ptr(mode)),64*(n+1)))
 # Keep CC restrictions. Reuse identical records and masks.
 for p,n in [(0x458b80+104*j,26)for j in range(13)]+[(0x459370,41)]:
  v=u(d,p+36)>>16
  adr=ins(p,n,4,struct.pack('<HH',mode,mode if v==21 else v))
  for k in refs(p):
   check(u(d,k+4)==n,'mask');w(k,struct.pack('<IH',adr,n+1))
 for p,sites in [(0x12072e4,[0xe2a15c,0xe2aa66]),(0x12074ec,[0xe2a12b])]:
  table(p,26 if p==0x12072e4 else 41,20,struct.pack('<5I',mode,0x24c,mode,0,0),sites)
 for k,n in [(0xe2a132,41),(0xe2a163,26),(0xe2aa91,26)]:wr(k,n,n+1)
 table(0x120c1c0,41,20,struct.pack('<5I',0,mode,0,0,0x24c),refs(0x120c1c0))
 for k in [0xe3847c,0xe384ca,0xe38518,0xe385d9,0xe38a6d,0xe38aa3,0xe38d07,0xe38d54]:wr(k,41,42)
 wr(0xe38e1c,40,41)
 check(u(d,0xe38e27)==B+0x120c1c0+40*20,'reverse lookup')
 w(0xe38e27,ptr(u(d,0xe3840f)+41*20))
 table(0x48a864,53,8,struct.pack('<II',mode,0x24c),[0x2c09aa]);wr(0x2c09bc,53,54)
 for p,v in [(0x12bfff8,0x24c),(0x12c0a38,0xbcd),(0x12c0b80,0xd70),(0x12c1010,text),(0x12c1b20,0xbcd),(0x12c1c68,0xd70)]:
  sites=refs(p)
  table(p,41,8,struct.pack('<II',mode,v),sites)
  for k in sites:
   if p==0x12bfff8:wr(k+5,41,42)
   elif p in (0x12c0b80,0x12c1010,0x12c1c68):wr(k+4,41,42)
 for x,sz,n,sites,counts in [
 (0x12199cc,12,57,[0x121d3b4],[0x121d3bc]),
 (0x1219ffc,12,57,[0x121d3b8],[]),
 (0x121a65c,12,68,[0x121d3d4,0x121d43c],[0x121d3d8,0x121d440]),
 (0x1225c84,16,56,[0x1226c30],[0x1226c2c]),
 (0x122d13c,12,54,[0x122d9f8],[0x122d9f6])]:
  new=bytearray(d[x+9*sz:x+10*sz])
  check(u(new,0)==21,'copy id')
  new[:4]=ptr(mode)
  if x==0x121a65c:struct.pack_into('<H',new,6,text)
  table(x,n,sz,bytes(new),sites)
  for k in counts:wr(k,n,n+1)
 for p,n in [(0x1220404,69),(0x12239e0,44)]:
  sites=refs(p)
  table(p,n,8,struct.pack('<II',mode,0xabd),sites)
  for k in sites:
   j=base.index(b'\x85'+bytes([n]),k+4,k+16)
   wr(j+1,n,n+1)
 # Bilingual picture-mode lists, 36-byte rows. Text 0xAC0 includes icon markup.
 for p in (0x1271f10,0x127fa40):
  row=bytearray(d[p+9*36:p+10*36])
  check(u(row,0)==21 and u(row,4)==0x09130004,'string')
  row[:4]=ptr(mode);struct.pack_into('<H',row,6,text)
  sites=refs(p);table(p,54,36,bytes(row),sites)
  for k in sites:wr(k+4,54,55)
  # Save the two adjacent records of the unrelated next descriptor.
  extra=p+54*36
  check(len(refs(extra))==1,'trailing table')
  k=refs(extra)[0]
  check(u(d,k+4)==2,'trailing rows')
  w(k,ptr(put(bytes(d[extra:extra+72]),extra)))
 for row,offset in memo.items():w(offset,row)
 if not collect:
  from wheel import install
  install(d,w,slots,mode,mapping)
 check(regions(d)==regions(base),'loader changed')
 return [dict(key='pm_'+k,offset=int(k,16),size=len(v)//2,before=orig,after=v,address=hex(B+int(k,16))) for k,orig,v in patches]

def titles(res):
 changes=[]
 for p,old,title in [(0xafc0e8,'Color Profile 1','Color Wheel'),(0x9f91ec,'色彩配置文件 1','色轮配置')]:
  orig=old.encode('utf-16le')
  new=title.ljust(len(old),'\0').encode('utf-16le')
  check(res[p:p+len(orig)]==orig,'caption')
  res[p:p+len(orig)]=new
  changes.append(dict(offset=p,before=orig.hex(),after=new.hex()))
 for p,old,title in [(0xafc154,'Color Profile 1','Color Wheel'),(0x9f922e,'色彩配置文件 1','色轮配置')]:
  orig=('@A0B2@'+old).encode('utf-16le')
  new=('@A05D@'+title.ljust(len(old),'\0')).encode('utf-16le')
  p-=12
  check(res[p:p+len(orig)]==orig and len(new)==len(orig),'localized profile string')
  res[p:p+len(new)]=new
  changes.append(dict(offset=p,before=orig.hex(),after=new.hex()))
 return changes

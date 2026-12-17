"""E125 Crop C1 + 1.4.9 nine ES sounds + photo AF-ON. Offline three-way build."""
import re
from crop import A, B, START, sha, check, regions, unpack, putblock, u, transpose, jump, pt, Path, struct, json, sys, pack
PINS=('7758308a3629647518b6ac3beb9edcde1ea25e46970b5a60da6116ed85d7a352','bbf4a7278b554f09b1cf31c60613fab073cfaddbc14ac1c2cc0b831647717e52','6d42990a233cf57b3c2ccff6959472a29ec44c6e568aec2d98bf6a5bf49b1d72')
D0=0xa7553c
NEW=0xba77e0
DELTA=NEW-D0
OLD=0x236700
FLAG=0x236794
AF=0x13fd
ZH=0x9e9de0
ZT=0x9fda90
LINK=0xa3c7f540
def chs(r,i):
 p=u(r,ZT+4*i)-LINK+ZH
 e=p
 while r[e:e+2]!=b'\0\0':e+=2
 return p,r[p:e].decode('utf-16le')
def rename(r):
 log=[];orig=bytes(r)
 # Redirect byte-identical duplicates within the Chinese string pool.
 seen={};slots=[]
 for i in range(3384):
  p,w=chs(orig,i)
  if w not in seen:seen[w]=p
  elif len(w)>=10 and seen[w]!=p:slots.append((len(w),p,i,seen[w]))
 slots.sort()
 for i in [*range(0xa03,0xa09),0xa0e,0xa0f,0xa10,0xa11,0xa15,0xa16,0xaba,0xaf7,0xafa]:
  p,old=chs(r,i)
  check('静音' in old,'shutter resource')
  word=old.replace(' 静音 ','电子快门').replace('静音','电子快门')
  if i==0xa0f:word='调整电子快门拍摄\r\n或快门减震拍摄的设置。'
  if i==0xa11:word='启用电子快门拍摄。\r\n闪光灯或 @A004@ 将不工作。\r\n请选择快门释放延迟时间。'
  dst=word.encode('utf-16le')+b'\0\0'
  if len(word)>len(old):
   slot=next(item for item in slots if item[0]>=len(word))
   slots.remove(slot);_,ptr,alias,existing=slot
   struct.pack_into('<I',r,ZT+4*alias,LINK+existing-ZH)
   struct.pack_into('<I',r,ZT+4*i,LINK+ptr-ZH)
   p=ptr
  r[p:p+len(dst)]=dst
  check(chs(r,i)[1]==word,'string')
  log.append(dict(id=hex(i),before=old,after=word))
 changes={int(q['id'],16):q['after'] for q in log}
 for i in range(3384):
  w=chs(r,i)[1]
  check(w==changes.get(i,chs(orig,i)[1]) and ('静音' not in w or i==0x9dc),'ZH regression '+hex(i))
 return log
def merge(files,out):
 check(not out.exists() and not out.with_suffix('.json').exists(),'new output only')
 raws=[f.read_bytes() for f in files]
 check(tuple(sha(x) for x in raws)==PINS,'input hashes / order')
 (v,_),(s,_),(c,h0)=map(unpack,raws)
 d=bytearray(c);fw=bytearray(raws[-1]);p=len(c)+64
 def res(raw):return transpose(raw[p+32:p+32+u(raw,p+12)])
 r=res(fw);sr=res(raws[1]);log=rename(r)
 edits=[];ptr=START+1668
 def put(q,x,name):
  e=q+len(x)
  check(d[q:e]==c[q:e] and not any(q<t and o<e for o,t,_ in edits),'overlap '+hex(q))
  check((v[q:e]==c[q:e] or START+1668<=q<e<=START+7744),'C1 ownership '+hex(q))
  d[q:e]=x;edits.append((q,e,name))
 def data(x,n):
  nonlocal ptr
  q=ptr;ptr+=(len(x)+3)&~3
  check(ptr<=START+7744,'C1 spare')
  put(q,x,n)
  return q
 def cp(q,n):put(q,s[q:q+n],'1.4.9')
 def hook(q,l,callback):
  a=A(ptr);callback(a)
  put(q,jump(q,data(a.end(),callback.__name__))+b'\xcb'*(l-5),callback.__name__)
 # Use the remaining space up to the next data area, preserving the stock
 # sound library at a7553c. Only segment 5's end changes, by 14 x 2 KiB.
 check(regions(c)[4][1]==NEW and u(c,0x21b45)==B+NEW and c[NEW:NEW+0x7000]==b'\xff'*0x7000,'sound space')
 put(0x21b45,pt(NEW+0x7000),'audio load end')
 # Relocate the compressed clips, decoder, sound cache, and selector tables.
 bank=bytearray(s[D0:0xa7c308])
 def relocate(q,target):
  struct.pack_into('<I',bank,q-D0,B+target)
 for q in (0xa7bbf2,0xa7bc06,0xa7bc7c,0xa7be3a,0xa7be67,*[0xa7be80+32*i+k for i in range(9) for k in [0,16]]):
  check(D0<=u(s,q)-B<0xa7c308,'source ptr')
  relocate(q,u(s,q)-B+DELTA)
 relocate(0xa7be4e,OLD)
 for q,dest in ((0xa7bc0d,0x2b95e2),(0xa7bc35,0x227a)):
  check(s[q]==0xdd and u(s,q+1)+q==dest+2**32,'call')
  struct.pack_into('<i',bank,q+1-D0,dest-q-DELTA)
 # The original allocator left partial runs reserved on wrap or fragmentation.
 # Keep at most 16 addresses and release everything except a complete run.
 # The camera owns its allocator bitmap. Never modify it from the patch.
 alloc=0xbae5b0;pages=0xbae6e0;busy=0xbae724
 put(pages,bytes(72),'page list and decoder lock')
 a=A(alloc)
 a.abs('fc de',pages);a.h('0c 9f 00')
 a.label('next');a.h('2c 00 40');a.call(0x227a)
 a.h('f1 d0 a0 00');a.branch('c8','failed')
 a.h('62 22 04 af 00');a.branch('c8','begin')
 a.h('2d 40 40 f1 67 bc');a.branch('c8','consecutive')
 a.label('begin');a.h('f1 d2 93 0c')
 a.label('consecutive');a.h('2b 01 af 08');a.branch('c8','got')
 a.h('f1 d8');a.abs('fc c8',pages+64);a.branch('c9','next')
 a.label('failed');a.h('08');a.branch('ca','free')
 a.label('got');a.h('22 e0')
 a.label('free');a.h('f1 d8');a.abs('fc c8',pages);a.branch('c8','done')
 a.h('22 fc f0 02');a.call(0x22b9);a.branch('ca','free')
 a.label('done');a.abs('fc de',0xa7c150+DELTA);a.h('aa 00');a.branch('c8','none')
 a.go(0xa7bc65+DELTA);a.label('none');a.go(0xa7bc6c+DELTA)
 check(len(a.buf)<160,'allocator size')
 put(alloc,a.end(),'bounded page allocation')
 bank[0xa7bc2f-D0:0xa7bc65-D0]=jump(0xa7bc2f+DELTA,alloc)+b'\xcb'*(0xa7bc65-0xa7bc2f-5)
 # The donor decoder has one global save area. Skip nested invocations.
 enter=alloc+160;leave=enter+48
 a=A(enter);a.abs('fc a8',busy);a.h('a0 00');a.branch('c8','acquire')
 a.h('00 df 00 04')
 a.label('acquire');a.h('80 01');a.abs('fc 82',busy);a.abs('fc dc',0xa7c170+DELTA);a.go(0xa7bbf6+DELTA)
 put(enter,a.end(),'decoder enter')
 bank[0xa7bbf0-D0:0xa7bbf6-D0]=jump(0xa7bbf0+DELTA,enter)+b'\xcb'
 a=A(leave);a.h('f0 0c 81 00');a.abs('fc 82',busy);a.h('84 df 00 04')
 put(leave,a.end(),'decoder leave')
 bank[0xa7be77-D0:0xa7be7c-D0]=jump(0xa7be77+DELTA,leave)
 # Inline range guard for the donor decoder. The factory menu allows 0..9.
 a=A(ptr);a.h('a0 09');a.branch('c7','ok');a.h('00');a.label('ok');a.h('a0 00');a.branch('c9','active')
 a.go(0xa7be63+DELTA);a.label('active');a.go(0xa7bc1b+DELTA)
 guard=data(a.end(),'sound ID guard')
 bank[0xa7bc14-D0:0xa7bc1b-D0]=jump(0xa7bc14+DELTA,guard)+b'\xcb\xcb'
 # Only import the active nine-sound paths. No old test clip, PM6 data
 # overwrite, or global replacement of the stock resource resolver.
 put(OLD,s[0x236740:0x236744]+pt(NEW)+s[0x236748:0x2367d4]+bytes(4),'playback descriptor and private gate')
 stub=bytearray(s[0x236580:0x2365a2])
 for k in [4,15]:stub[k:k+4]=pt(FLAG)
 stub[21:25]=pt(OLD)
 stub[-5:]=jump(0x236680+len(stub)-5,0x783026)
 put(0x236680,stub,'moved playback bridge')
 put(0x783020,jump(0x783020,0x236680)+b'\xcb','playback')
 # The donor used global playback edits. Limit the special channel
 # and volume to our descriptor. The RIFF path changes A0 before 783197. Read *SP[0x10].
 def channel(a):
  a.h('5c 10 70');a.abs('fc c8',OLD);a.branch('c9','stock')
  a.h('58 40 a0 01');a.branch('c9','skip');a.go(0x78319d)
  a.label('stock');a.h('58 40 a0 00');a.branch('c9','normal')
  a.label('skip');a.go(0x7831b4)
  a.label('normal');a.go(0x78319d)
 hook(0x783197,6,channel)
 def volume(a):
  a.h('5c 10 70');a.abs('fc c8',OLD);a.branch('c9','stock')
  a.h('80 64');a.go(0x7834f0)
  a.label('stock');a.h('f1 d8');a.call(0x782afe,0x80,0x10);a.go(0x7834f0)
 hook(0x7834eb,5,volume)
 for entry,ln,call,flag in [(0x70c240,0x84,0x70c26a,0x70c28e),(0x70e5b4,0x83,0x70e5de,0x70e602)]:
  code=bytearray(s[entry:entry+ln])
  struct.pack_into('<i',code,call+1-entry,0xa7bbf0+DELTA-call)
  code[flag-entry:flag-entry+4]=pt(FLAG)
  put(entry,code,'shutter event')
 cp(0x84b831,5);cp(0x84e53b,8)
 # Add private strings to C1's Q-LUT lookup instead of overwriting other menus.
 titles=[]
 def text(z):
  if z not in titles:titles.append(z)
  return 0x7f13+titles.index(z)
 def label(z):return pack('<HH',4,text(z))
 for base in [0xa7c180,0xa7c210,0xa7c290]:
  for i in range(10):
   k=base+12*i+4
   word=chs(sr,struct.unpack_from('<H',s,k+2)[0])[1].strip()
   bank[k-D0:k+4-D0]=label(word)
 put(NEW,bank,'ES sound library')
 put(0x4d20dc,pt(0xa7c200+DELTA),'sound IDs')
 cp(0x4d20e4,1)
 for q,n in [(0x27661c,16),(0x11fa854,16),(0x11feaf0,8),(0x1203c62,12)]:cp(q,n)
 for q in (0x12112bc,0x1230a24):
  row=bytearray(s[q:q+28])
  row[8:12]=row[16:20]=label('电子快门声')
  row[24:28]=pt(0xa7c180+DELTA)
  put(q,row,'ES menu')
 # Private entry preserves the factory color filter and all 114 original dialogs.
 title=data(label('电子快门声')+c[0x128d984:0x128d988],'sound title')
 extra=pack('<6I',0x7b,B+title,10,B+0xa7c210+DELTA,B+0xa7c290+DELTA,0)
 dialogs=data(c[0x1291374:0x1291e24]+extra,'dialogs')
 put(0xedc7fa,pt(dialogs),'dialog table');put(0xedc80e,b'\x73','dialog count')
 put(0x124ea20,pack('<III',0x401,27,0x7b),'sound dialog')
 # Photo button only. Existing movie S-AF and AEL/AFL assignments are unchanged.
 sel={}
 for i in range(10):
  q=0x4ce5b4+i*20;size=u(c,q+12)&65535;pos=u(c,q+4)-B
  choices=bytes(c[pos:pos+size])
  check(size in (60,62) and choices[-2:]==pack('<H',2000),'button enum')
  if choices not in sel:sel[choices]=data(choices[:2]+pack('<H',AF)+choices[2:],'photo button choices')
  put(q+4,pt(sel[choices]),'photo button table')
  put(q+12,pack('<H',size+2),'photo button count')
 def remap(a):
  a.test(AF);a.branch('c9','old');a.h('80 45')
  a.label('old');a.h('82 8c');a.call(0xd11e02,0xc0,8);a.go(0xd11cf2)
 hook(0xd11ceb,7,remap)
 # Permit the new value on the photo function selector only.
 def allow_af(a):
  a.h('fa c9');a.buf+=pack('<H',AF);a.branch('c9','ordinary')
  for sid in (47,48,49,571,572,573,54,55,56,1264):
   a.test(sid);a.branch('c8','allow')
  a.label('ordinary');a.h('f0 04 f8 25 24 f0 f1');a.go(0xe29aaf)
  a.label('allow');a.h('80 01');a.go(0xe29aaf)
 hook(0xe29aa8,7,allow_af)
 name=label('AF-ON')
 desc=label('按下按钮触发相机对焦活动')
 for pos,count,msg in [(0x128c044,47,name),(0x128c3a4,47,desc),(0x126f0cc,42,name),(0x127cbfc,42,name)]:
  table=data(pack('<I',AF)+msg+c[pos+8:pos+12]+c[pos:pos+12*count],'AF label table')
  for mt in re.finditer(re.escape(pt(pos)),c):
   q=mt.start()
   if count==47:
    countpos=q-10 if msg==name else q-14
   else:
    if u(c,q-12) not in [0x2f,0x31,0x30,0x23b,0x23c,0x23d,0x36,0x37,0x4f0,0x38]:continue
    countpos=q+4
   check(struct.unpack_from('<H',c,countpos)[0]==count,'UI count '+hex(q))
   put(q,pt(table),'button label pointer')
   put(countpos,pack('<H',count+1),'button label size')
 arr=[data(z.encode('utf-16le')+bytes(2),'custom text') for z in titles]
 tab=data(c[0x76db24:0x76db30]+b''.join(pt(k) for k in arr),'string lookup')
 put(0x76da83,pack('<H',0x7f13+len(arr)),'string limit')
 put(0x76da8e,pt(tab),'string lookup')
 check(all(any(lo<=q<e<=hi for lo,hi,_ in regions(d)) or q in (0x21b45,0x27661c) for q,e,_ in edits),'loaded')
 putblock(fw,0,d);putblock(fw,p,r);dd,h=unpack(fw)
 check(dd==d and h[2:]==h0[2:] and res(fw)==r,'output integrity')
 meta=dict(inputs=PINS,sha256=sha(fw),blocks=h,labels=log,strings=titles,changes=[(hex(q),e-q,n) for q,e,n in edits],spare=START+7744-ptr,decoder=hex(0xa7bbf0+DELTA))
 out.write_bytes(fw);out.with_suffix('.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding='utf8')
 print(sha(fw),meta['spare'],meta['decoder'])
if __name__=='__main__':merge([Path(v) for v in sys.argv[1:4]],Path(sys.argv[4]))

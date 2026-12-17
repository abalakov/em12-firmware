"""Read-only independent post-build checks for E125-Crop-C2."""
from build import *
from merge_sound import chs,PINS
raw,c1,snd=[Path(k).read_bytes() for k in sys.argv[1:4]]
manifest=json.loads(Path(sys.argv[1]).with_suffix('.json').read_text(encoding='utf8'))
check([sha(snd),sha(c1)]==list(PINS[1:]) and sha(raw)==manifest['sha256'],'input hash')
m,hh=unpack(raw);c,cb=unpack(c1);s,_=unpack(snd)
check(hh==manifest['blocks'] and hh[2:]==cb[2:] and len(raw)==len(c1),'OE blocks')
print('PASS five OE checksums, equal size, blocks 2..4 unchanged',sha(raw))
copy=bytearray(m)
for st,n,_ in manifest['changes']:
 p=int(st,16);copy[p:p+n]=c[p:p+n]
check(copy==c,'change map')
check(m[0xa7553c:0xa7c308]==c[0xa7553c:0xa7c308],'factory sound data')
check(m[0xba77e0:0xbade94]==s[0xa7553c:0xa7bbf0],'donor sound data')
print('PASS unchanged factory bank and bit-identical compressed payloads',sha(m[0xba77e0:0xbade94]))
for i in range(9):
 p=0xa7be80+i*32;r=p+0x1322a4
 check(all(u(m,r+k)-u(s,p+k)==(0x1322a4 if k in (0,16) else 0) for k in range(0,32,4)),'relocation')
for i in range(10):
 q=0x4ce5b4+20*i
 def options(x):
  p=u(x,q+4)-B;return x[p:p+(u(x,q+12)&65535)]
 orig,new=options(c),options(m)
 check(orig[:2]+b'\xfd\x13'+orig[2:]==new,'photo settings')
check(m[0x4ce67c:0x4ce744]==c[0x4ce67c:0x4ce744],'movie table')
print('PASS 9 audio metadata records, 10 photo function lists, movie table preserved')
p=len(c)+64
def res(x):return transpose(x[p+32:p+32+u(x,p+12)])
r0,r1=res(c1),res(raw)
check(r0[:0x9e9de0]==r1[:0x9e9de0] and r0[0xa00f70:]==r1[0xa00f70:],'non-ZH changes')
diff={i for i in range(3384) if chs(r0,i)[1]!=chs(r1,i)[1]}
check(diff=={i for i in range(3384) if '静音' in chs(r0,i)[1] and i!=0x9dc} and len(diff)==15,'shutter labels')
check(all('电子快门' in chs(r1,i)[1] for i in diff),'wording')
print('PASS 15 shutter labels, 3369 other zh-CN entries unchanged, all other language pools unchanged')
print('PASS recorded patches cover all main block differences',len(manifest['changes']))

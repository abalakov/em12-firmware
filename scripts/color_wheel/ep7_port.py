"""Extract the donor E142 wheel layout, verify the native E125 equivalent."""
from build import root,check,u,sha,transpose,struct,json,Path,total,cfg
DONOR="9d1610124ad98f6edae4540182205f06c9c703d9033ef0c4f19847193f95eaeb"
TEXTURE="99d47ef8af4e39416673012a286d8d3aca3015e3a2888c3a45bf9b7327d7b8bb"
def extract(raw,donor=False):
 check(sha(raw)==(DONOR if donor else cfg['base']),'unknown donor or target')
 bank={}
 p=0
 for key in (0,1,6):
  n=u(raw,p+12)
  check(raw[p+20]==key,'bank')
  d=bank[key]=transpose(raw[p+32:p+32+n])
  check((total(d)+total(raw[p:p+32])+total(raw[p+32+n:p+64+n]))&0xffffffff==0,'checksum')
  p+=n+64
 index,rects,ids=(4,0xef899c,0xef9a2c) if donor else (5,0xfe1a08,0xfe2310)
 resources=bank[6]
 start=u(resources,16*index)-u(resources,0)+0x3e0+0x800
 atlas=resources[start:start+0x100000]
 check(sha(atlas)==TEXTURE,'atlas')
 d=bank[0]
 mapping=list(struct.iter_unpack('<II',d[ids:ids+26*8]))
 first=457 if donor else 210
 check(mapping==[(first+j,23+j) for j in range(26)],'sprite ids')
 tiles=[struct.unpack_from('<4H',d,rects+8*j) for _,j in mapping]
 obj={'source':sha(raw),'atlas':sha(atlas),'bank6_offset':hex(start),'codes':[i for i,_ in mapping],'tiles':tiles}
 if donor:
  check(u(d,0xc2fd1d)==u(d,0xc2fd34)==0x6d0000,'renderer workspace')
  obj['workspace']=u(d,0xc2fd1d)
  obj['profile1']=[]
  for ptr in (0x113a4b8,0x113a570):
   pm,sid=struct.unpack_from('<II',d,ptr)
   check(pm==54,'Color Profile 1')
   obj['profile1'].append([sid,u(d,0x4b6bf4+4*sid)])
  check(obj['profile1']==[[909,0xf6ca],[912,0xf6da]],'E142 SCP')
 return obj,atlas
def export(source,target,out):
 ep,x=extract(Path(source).read_bytes(),True)
 em,y=extract(Path(target).read_bytes())
 check(x==y and ep['tiles']==em['tiles'],'E142/E125 asset mismatch')
 Path(out).write_bytes(x)
 (root/'ep7.json').write_text(json.dumps(dict(E142=ep,E125=em),indent=2))
def install(d,emit,hook):
 port=json.loads((root/'ep7.json').read_text())
 donor=port['E142']
 check(donor['source']==DONOR and donor['atlas']==port['E125']['atlas']==TEXTURE,'texture')
 check(port['E125']['source']==cfg['base'] and donor['tiles']==port['E125']['tiles'],'target')
 for i,(p,q,t) in enumerate(zip(donor['codes'],port['E125']['codes'],donor['tiles'],strict=True)):
  check(p==457+i and q==p-247 and struct.unpack_from('<II',d,0xfe2310+i*8)==(q,i+23),'sprite')
  check(list(struct.unpack_from('<4H',d,0xfe1a08+(i+23)*8))==t,'bounds')
 check(len(donor['tiles'])==26 and donor['workspace']==0x6d0000,'E142 context 3')
 check(donor['profile1']==[[909,0xf6ca],[912,0xf6da]],'E142 SCP')
 # Use the E142 buffer budget for 3 only. Preserve E125 pool, allocator,
 # release path and every other context, particularly 2 (Color Creator).
 n=struct.pack('<I',donor['workspace'])
 def wheel_heap(c):
  c.h('2c 48 01 42 04 fc cc');c.buf+=n
  c.h('04 95 17 9c');c.callto(0x3f0813,0xf0,0x3c)
  c.h('fc 81 74 37 65 62 fc ce');c.buf+=n
  c.go(0xc8b405);return c
 hook(0xc8b377,'2c 48 01 ca 29',emit(wheel_heap))
if __name__=='__main__':
 import sys
 export(*sys.argv[1:])

import fs from 'node:fs';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';


const base=0x60021020, hook=0x4b33fa, resume=0x4b3409;
const [src,dst]=process.argv.slice(2);if(!src||!dst||fs.existsSync(dst)||fs.existsSync(dst+'.json'))throw Error('Usage: node patch_e125_d13_iso_nr.mjs INPUT.BIN NEW_OUTPUT.BIN');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const input=fs.readFileSync(src);assert(['d5ca2cb0edf053d66963d7cbeb72fb56ea7124401d0d601505dc015455cb66fc','5669ff429b8d217cbcd004f936d13cb1add36705a7eab4152ae93135faf498e5','6af5a2be58637dd376f8a387b9c9a80a934deccc130e73a1585d56003efa300e'].includes(hash(input)),'Unsupported D13 source');
const lanes=[1,3,0,2,6,4,7,5,11,10,9,8,13,14,12,15];
function transform(data,enc){const out=Buffer.alloc(data.length);for(let p=0;p<data.length;p+=16)for(let k=0;k<16;k++)if(enc)out[p+lanes[k]]=data[p+k]^255;else out[p+k]=data[p+lanes[k]]^255;return out;}
function sum32(data){let r=0;for(let p=0;p<data.length;p+=4)r=(r+data.readUInt32LE(p))>>>0;return r;}
const len=input.readUInt32LE(12),tail=32+len,before=transform(input.subarray(32,tail),false),body=Buffer.from(before);
const legacy=before.subarray(hook,resume);assert.equal(legacy.toString('hex'),'fa42070710a0fec80828fffa520707');
const jump=(from,to)=>{const a=Buffer.from('dc00000000','hex');a.writeInt32LE(to-from,1);return a;};
// D13 has 82 erased bytes immediately after an unconditional function return.
// The revised helper layout is disjoint from the published preview/EXIF patches.
const entry=0xbae68e, fallback=0xbae6ba, guard=0xbae6c6, caveEnd=0xbae6e0;
const h=x=>Buffer.from(x,'hex');
assert.equal(before.subarray(entry-3,entry).toString('hex'),'df0004');
assert(before.subarray(entry,caveEnd).every(x=>x===255));
for(let p=0;p<before.length-6;p++){
 const abs=before.readUInt32LE(p)-base;
 assert(!(abs>=entry&&abs<caveEnd),'Existing absolute reference in helper region');
 if([0xdc,0xdd,0xcc,0xcd].includes(before[p])){
  const target=p+([0xdc,0xdd].includes(before[p])?before.readInt32LE(p+1):before.readInt16LE(p+1));
  assert(!(target>=entry&&target<caveEnd),'Existing relative reference in helper region');
 }
}
const br=(op,from,to)=>{assert(to-from>=-128&&to-from<=127);return Buffer.from([op,(to-from)&255]);};
const chunks=[];let pc=entry;
const emit=b=>{chunks.push(b);pc+=b.length;};
const bytes=s=>emit(h(s));
const legacyBranch=op=>emit(br(op,pc,fallback));
// Save registers; check callback and both pointers before dereferencing.
bytes('cff870fcc8aef84160');legacyBranch(0xc9);
bytes('f84007a062');legacyBranch(0xc9);
bytes('f82004');
bytes('fa601601fac8000a');legacyBranch(0xc4);bytes('fac8000d');legacyBranch(0xc5);
bytes('cef8');emit(jump(pc,resume));
const entryCode=Buffer.concat(chunks);
const fallbackCode=Buffer.concat([h('cef8'),legacy.subarray(0,5),jump(fallback+7,hook+5)]);
const guardCode=Buffer.concat([h('fac80010'),br(0xc8,guard+4,guard+12),h('fac81001'),br(0xc9,guard+10,guard+17),jump(guard+12,0x4b33ab),jump(guard+17,0x4b3409)]); const guardHook=Buffer.concat([jump(0x4b33a5,guard),h('cb')]); assert.equal(before.subarray(0x4b33a5,0x4b33ab).toString('hex'),'fac80010c960'); const caves=[[entry,entryCode,44],[fallback,fallbackCode,12],[guard,guardCode,22]];
for(const [at,code,limit] of caves)assert(code.length<=limit&&at+code.length<=caveEnd);
assert(entry+entryCode.length===fallback&&fallback+fallbackCode.length===guard);
const hookCode=jump(hook,entry);
// Verify the actual D13 loader descriptor table, using the firmware itself.
const ranges=[];for(let i=0;i<9;i++){const c=before.readUInt32LE(0x6004354c-base+i*4)-base;assert.equal(before.subarray(c,c+2).toString('hex'),'fccc');const a=0x60027450-base+i*12;ranges.push([before.readUInt32LE(a)-base,before.readUInt32LE(c+2)-base]);}
for(const [at,code] of [[hook,hookCode],[0x4b33a5,guardHook],...caves])assert(ranges.some(([lo,hi])=>at>=lo&&at+code.length<=hi));
const patches=[[hook,hookCode],[0x4b33a5,guardHook],...caves.map(([at,code])=>[at,code])];for(const [at,b] of patches)b.copy(body,at);
const output=Buffer.from(input);transform(body,true).copy(output,32);output.writeUInt32LE(0,tail+28);output.writeUInt32LE((-sum32(output.subarray(0,32))-sum32(body)-sum32(output.subarray(tail,tail+32)))>>>0,tail+28);assert(transform(output.subarray(32,tail),false).equals(body));
let off=0,block=0;while(off<output.length){const n=output.readUInt32LE(off+12),end=off+n+64,encoded=output.subarray(off+32,end-32);const plain=output.readUInt16LE(off+20)?transform(encoded,false):encoded;assert.equal((sum32(output.subarray(off,off+32))+sum32(plain)+sum32(output.subarray(end-32,end)))>>>0,0);if(block>0)assert(output.subarray(off,end).equals(input.subarray(off,end)));off=end;block++;}assert.equal(block,5);assert.equal(off,output.length);
for(let i=0;i<body.length;i++)if(body[i]!==before[i])assert(patches.some(([at,b])=>i>=at&&i<at+b.length));
fs.writeFileSync(dst,output);fs.writeFileSync(dst+'.json',JSON.stringify({input:hash(input),output:hash(output),changes:patches.map(([offset,b])=>({offset,length:b.length})),blocksVerified:block,scope:'D1 ISO-dependent JPEG noise filter; native recorder Sv; preserves states 0x1000 and 0x0110'},null,2));console.log('D1 ISO NR',hash(output),'verified blocks',block);














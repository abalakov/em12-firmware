// E125 v1.6.0 D13: capture-time Q-LUT name in the EXIF UserComment field.
// First apply patch_e125_d13_preview.mjs (upstream PR #5); this patch reuses the
// inactive tail of the bitmap text helper. Accepts only known source hashes.
// Usage: node patch_e125_d13_exif.mjs PREVIEW_FIXED.BIN NEW_OUTPUT.BIN
import fs from 'node:fs';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
const {chunks,labels}=(()=>{
const base=0x60021020;
const chunks=new Map(), labels=new Map(), fix=[];let pc,part;
function start(at){part=[];chunks.set(at,part);pc=at;}
function b(...xs){part.push(...xs);pc+=xs.length;}
function label(name){labels.set(name,pc);}
function branch(op,name){fix.push([pc,name,1,part,part.length]);b(op,0);}
function jump(name){fix.push([pc,name,4,part,part.length]);b(0xdc,0,0,0,0);} function near(name){fix.push([pc,name,2,part,part.length]);b(0xcc,0,0);}
function call(name){fix.push([pc,name,4,part,part.length]);b(0xdd,0,0,0,0,0xf0,0x28);}
const imm=v=>[v&255,v>>>8&255,v>>>16&255,v>>>24&255];
// Original reader first half, including the same active flag and slot checks.
start(0x4c2a3c);label('ui');b(0xcf,0x08,0x0c,0x92,0xfc,0x8e,...imm(0x604e3970));
b(0xf8,0x42,0x1c,0xf8,0xec,0x40);branch(0xc8,'normalReturn');b(0xf8,0xe0,0x0f,0xa0,10);branch(0xc6,'normalReturn');b(0xfc,0x82,...imm(0x604e3978));
label('select');b(0x85,20,0xf2,0x44,0x82,0xfc,0xdd,...imm(0x604e3994),0xf1,0x61,0x97); // d2=offset, a3=fallback
b(0xfa,0xca,0xa0,0);branch(0xc6,'fallback');b(0xf8,0x26,8,0xb5,0);branch(0xc8,'fallback');b(0x75,0xfc,0xc9,...imm(0x34425351));branch(0xc9,'fallback');b(0xfa,0x25,0xfc,0x3f,0xb5,0);branch(0xc8,'fallback');b(0xfa,0xd1,0xa0,0x28,0xf1,0x69,0xf0,0x41,0xa0,0x20);branch(0xc4,'fallback');b(0xa0,0x7f);branch(0xc4,'selected');label('fallback');b(0x9d);
label('selected');b(0xaf,0);branch(0xc8,'uiDestination');jump('exifHeader');label('uiDestination');b(0xfc,0xdc,...imm(0x604e397c));
label('copy');b(0x8a,19);label('next');b(0xf0,0x41,0xa0,0x20);branch(0xc4,'end');b(0xa0,0x7f);branch(0xc6,'end');b(0xf0,0x50,0x45,0x41,0x2a,0xff);branch(0xc9,'next');label('end');b(0,0xf0,0x50,0xaf,0);branch(0xc9,'customReturn');b(0x80,1,0xfc,0x82,...imm(0x604e3970));label('normalReturn');b(0xce,0x08);label('customReturn');b(0xdf,0xf0,0x28);
// Alternate entry receives QSC4 in a2, request flags in d2, empty UserComment destination in a0.
start(0x144bfca);label('exifEntry');b(0x88,0xf8,0xe0,0x1f,0x28,0xf0,0xa0,10);branch(0xc6,'invalid');b(0x8f,1);jump('select');label('invalid');b(0xdf,0xf0,0x28);

// ASCII header, then reuse the existing bounded character copy loop.
start(0xba77d2);label('exifHeader');b(0xfc,0xcc,...imm(0x49435341),0x60,0x80,0x49);jump('exifTail');
start(0x5b1fd3);label('exifTail');b(0xf8,0x50,4,0x20,8,0xf8,0x41,5);jump('strip');
start(0x4c2406);label('strip');b(0xa0,0x7c);branch(0xc9,'copyName');b(0x21,6);label('copyName');near('copy');
for(const [at,n,width,buf,i] of fix){const d=labels.get(n)-at;assert(Number.isInteger(d),n);if(width===1){assert(d>=-128&&d<=127,`${n} ${d}`);buf[i+1]=d&255;}else if(width===2){assert(d>=-32768&&d<=32767);buf.splice(i+1,2,d&255,d>>>8&255);}else buf.splice(i+1,4,...imm(d));}
for(const [at,bytes] of chunks)console.log(at.toString(16),bytes.length,(at+bytes.length).toString(16));
return {chunks,labels};


})();
const base=0x60021020, hook=0x12c5913, cave=0xbae61c, exit=0xbae671, resume=0x12c591a, acquire=0x55f5e4, commentCave=0x4c2b9a;
const src=process.argv[2], dst=process.argv[3];
if(!src||!dst||fs.existsSync(dst)||fs.existsSync(dst+'.json'))throw Error('Usage: node patch_e125_d13_exif.mjs PREVIEW_FIXED.BIN NEW_OUTPUT.BIN');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const input=fs.readFileSync(src);assert(['705b633f528e47f7db672c363ab426fea45a5e6a79c38ee55bcd3a793909ec4b','5669ff429b8d217cbcd004f936d13cb1add36705a7eab4152ae93135faf498e5'].includes(hash(input)),'Wrong source: apply the D13 preview patch first');
const lanes=[1,3,0,2,6,4,7,5,11,10,9,8,13,14,12,15];
function transform(data,enc){const out=Buffer.alloc(data.length);for(let p=0;p<data.length;p+=16)for(let k=0;k<16;k++)if(enc)out[p+lanes[k]]=data[p+k]^255;else out[p+k]=data[p+lanes[k]]^255;return out;}
function sum32(data){let r=0;for(let p=0;p<data.length;p+=4)r=(r+data.readUInt32LE(p))>>>0;return r;}
const len=input.readUInt32LE(12),tail=32+len,before=transform(input.subarray(32,tail),false),body=Buffer.from(before);
assert.equal(before.subarray(hook,resume).toString('hex'),'ddd19c29fff028');
const jump=(from,to)=>{const a=Buffer.from('dc00000000','hex');a.writeInt32LE(to-from,1);return a;};
// Record the bank name during LUT acquisition, only for a matching recorder callback.
// The acquisition request determines the slot; cache reuse remains a separate hardware verification.
const arr=[];const emit=(...xs)=>arr.push(...xs);const branch=(op,target)=>{const at=cave+arr.length;assert(target-at>=-128&&target-at<=127);emit(op,(target-at)&255);};
emit(0xcf,0xf8,0x82); // save all registers, d2=requested slot/flags
emit(0xf8,0x20,0x04,0xf1,0xd0,0xf8,0xc4,0x18,0xa0,0x61);branch(0xc9,exit); // parameter in observed SDRAM
emit(0xfa,0x00,0xa0,0xd3,0xfc,0xc8,0xae,0xf8,0x41,0x60);branch(0xc9,exit); // exact recorder callback
emit(0xfa,0x20,0xa4,0xd3,0xf1,0xd0,0xf8,0xc4,0x18,0xa0,0x62);branch(0xc9,exit); // context in recorder SDRAM
emit(0xf8,0x20,0x1c,0xb0,0);branch(0xc8,exit); // actual recorder EXIF buffer, check non-null
emit(...jump(cave+arr.length,commentCave));
const code=Buffer.from(arr);
// Do not overwrite an existing encoded comment. The shared reader resolves the requested slot.
const nameCall=Buffer.from('dd00000000f028','hex');nameCall.writeInt32LE(labels.get('exifEntry')-(commentCave+9),1);
const commentCode=Buffer.concat([Buffer.from('fad07c0670a000c909','hex'),nameCall,jump(commentCave+16,exit)]);
const call=Buffer.from('dd00000000f028','hex');call.writeInt32LE(acquire-(exit+2),1);
const exitCode=Buffer.concat([Buffer.from([0xce,0xf8]),call,jump(exit+9,resume)]);
const hookCode=Buffer.concat([jump(hook,cave),Buffer.from([0xcb,0xcb])]);
assert.equal(before.subarray(commentCave,0x4c2bb1).toString('hex'),'8900f0985828fc83021f4662582cfc81041f4662dff040');
for(const [at,bytes] of [[cave,code],[exit,exitCode],[commentCave,commentCode]]){
  assert(at===cave?bytes.length<=52:at===exit?bytes.length<=15:bytes.length<=23);
  if(at!==commentCave)assert(before.subarray(at,at+bytes.length).every(x=>x===255));
  for(let p=0;p<before.length-6;p++){
    if(p>=at&&p<at+bytes.length)continue;
    const abs=before.readUInt32LE(p);assert(!(abs>=base+at&&abs<base+at+bytes.length),`absolute cave reference ${p.toString(16)}`);
    if(before[p]===0xdc||before[p]===0xdd){const target=p+before.readInt32LE(p+1);assert(!(target>=at&&target<at+bytes.length),`relative cave reference ${p.toString(16)}`);}
    if(at===commentCave&&(before[p]===0xcc||before[p]===0xcd)){const target=p+before.readInt16LE(p+1);assert(!(target>=at&&target<at+bytes.length),`relative16 cave reference ${p.toString(16)}`);}
  }
}
// The two original name-reader entry points have distinct calling conventions.
// This compares all normal UI results against the original implementation, then exercises the complete capture hook.
const nameChunks=[...chunks].map(([at,bytes])=>[at,Buffer.from(bytes)]);
const limits=new Map([[0x4c2a3c,0x4c2ad1],[0x144bfca,0x144bfe0],[0xba77d2,0xba77e0],[0x5b1fd3,0x5b1fe0],[0x4c2406,0x4c2410]]);
for(const [at,bytes] of nameChunks){
  assert(at+bytes.length<=limits.get(at));
  if(at!==0x4c2a3c&&at!==0x4c2406)assert(before.subarray(at,at+bytes.length).every(x=>x===255));
  if(at===0x4c2406)assert.equal(before.subarray(at,at+9).toString('hex'),'fff040dc177cffff00'); // exact unused tail anchor
  for(let p=0;p<before.length-6;p++){
    if(p>=at&&p<limits.get(at))continue;
    if(at===0x4c2a3c&&p>=0x4c2a3c&&p<0x4c2ad1)continue;
    const abs=before.readUInt32LE(p)-base;
    if(at!==0x4c2a3c||abs!==at)assert(!(abs>=at&&abs<at+bytes.length),`absolute name cave reference ${p.toString(16)}`);
    if(before[p]===0xdc||before[p]===0xdd){const target=p+before.readInt32LE(p+1);if(at!==0x4c2a3c||target!==at)assert(!(target>=at&&target<at+bytes.length),`relative name cave reference ${p.toString(16)}`);}
    if(before[p]===0xcc||before[p]===0xcd){const target=p+before.readInt16LE(p+1);if(at!==0x4c2a3c||target!==at)assert(!(target>=at&&target<at+bytes.length),`relative16 name cave reference ${p.toString(16)}`);}
  }
}
const patches=[[hook,hookCode],[cave,code],[exit,exitCode],[commentCave,commentCode],...nameChunks];for(const [at,bytes] of patches)bytes.copy(body,at);
const output=Buffer.from(input);transform(body,true).copy(output,32);output.writeUInt32LE(0,tail+28);output.writeUInt32LE((-sum32(output.subarray(0,32))-sum32(body)-sum32(output.subarray(tail,tail+32)))>>>0,tail+28);assert(transform(output.subarray(32,tail),false).equals(body));
let off=0,block=0;while(off<output.length){const n=output.readUInt32LE(off+12),end=off+n+64,encoded=output.subarray(off+32,end-32);const plain=output.readUInt16LE(off+20)?transform(encoded,false):encoded;assert.equal((sum32(output.subarray(off,off+32))+sum32(plain)+sum32(output.subarray(end-32,end)))>>>0,0);if(block>0)assert(output.subarray(off,end).equals(input.subarray(off,end)));off=end;block++;}assert.equal(block,5);assert.equal(off,output.length);
for(let i=0;i<body.length;i++)if(body[i]!==before[i])assert(patches.some(([at,bytes])=>i>=at&&i<at+bytes.length));
fs.writeFileSync(dst,output);fs.writeFileSync(dst+'.json',JSON.stringify({input:hash(input),output:hash(output),changes:patches.map(([offset,b])=>({offset,length:b.length})),blocksVerified:block,scope:'Capture-time ASCII Q-LUT bank name'},null,2));console.log('EXIF TEST5F',hash(output),'verified blocks',block);






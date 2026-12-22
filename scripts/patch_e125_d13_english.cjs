const fs = require('node:fs');
const crypto = require('node:crypto');
const input = process.argv[2];
const output = process.argv[3];
if (!input || !output || fs.existsSync(output) || fs.existsSync(output + '.json')) {
  throw Error('Usage: node patch_e125_d13_english.cjs SOURCE.BIN NEW_OUTPUT.BIN');
}
const original = fs.readFileSync(input);
const hash = data => crypto.createHash('sha256').update(data).digest('hex');
if (hash(original) !== 'd5ca2cb0edf053d66963d7cbeb72fb56ea7124401d0d601505dc015455cb66fc') throw Error('Wrong source firmware');
const lanes = [1,3,0,2,6,4,7,5,11,10,9,8,13,14,12,15];
const imageBase = 0x60021020;
const patched = Buffer.from(original);
function transform(data, encode) {
  const result = Buffer.alloc(data.length);
  for (let p = 0; p < data.length; p += 16) for (let k = 0; k < 16; k++) {
    if (encode) result[p+lanes[k]] = data[p+k]^255;
    else result[p+k] = data[p+lanes[k]]^255;
  }
  return result;
}
function sum32(data) {
  let result = 0;
  for(let i=0;i<data.length;i+=4) result=(result+data.readUInt32LE(i))>>>0;
  return result;
}
const len = original.readUInt32LE(12);
const body = transform(original.subarray(32,32+len),false);
const before = Buffer.from(body);
const changes = [];
function textAt(data, pos) {
  let end = pos;
  while (data.readUInt16LE(end)!==0) end+=2;
  return data.subarray(pos,end).toString('utf16le');
}
function patchPool(start,end,entries,expectedRefs) {
  for(let i=0;i<entries.length;i++) {
    const [pos,oldText,newText]=entries[i];
    const limit=i+1<entries.length?entries[i+1][0]:end;
    if(pos<start||limit> end||textAt(before,pos)!==oldText) throw Error('Unexpected input text');
    const oldEnd=pos+(oldText.length+1)*2;
    const encoded=Buffer.from(newText+'\0','utf16le');
    if(pos+encoded.length>limit) throw Error('Text exceeds original allocation: '+newText);
    if(before.subarray(oldEnd,limit).some(v=>v!==0)) throw Error('Nonzero padding at '+pos.toString(16));
    body.fill(0,pos,limit);
    encoded.copy(body,pos);
    if(textAt(body,pos)!==newText) throw Error('Text validation failed');
    const ptr=Buffer.alloc(4);ptr.writeUInt32LE(imageBase+pos);
    let p=0,refs=[];
    while((p=before.indexOf(ptr,p))!==-1){refs.push(p);p+=4;}
    if(refs.length!==expectedRefs(pos)||refs.some(p=>body.readUInt32LE(p)!==before.readUInt32LE(p))) throw Error('String reference changed');
    changes.push({oldOffset:pos.toString(16),oldText,newText,newOffset:pos.toString(16),references:refs.map(k=>k.toString(16))});
  }
}
patchPool(0x4b2d20,0x4b2d60,[
  [0x4b2d20,'调节JPEG图像降噪和锐化','JPEG NR/Sharp'],
  [0x4b2d3c,'降低JPEG图像的降噪和锐化强度。','Reduce NR/Sharpen'],
],()=>1);
const af=[];
for(let i=1;i<=5;i++) af.push([0x4ca64c+(i-1)*20,'自定义对焦选项'+i,'AF Set '+i]);
for(let i=1;i<=5;i++) af.push([0x4ca6b0+(i-1)*16,'自定义对焦'+i,'AF '+i]);
patchPool(0x4ca64c,0x4ca700,af,()=>2);
patchPool(0x4bb7b8,0x4bb930,[
  [0x4bb7b8,'关','0'],[0x4bb7bc,'原声','Std'],[0x4bb7c4,'轻响','Sft'],[0x4bb7cc,'连响','3x'],
  [0x4bb7d4,'PENTAX ME','PENTAX ME'],[0x4bb7e8,'A92','A92'],[0x4bb7f0,'Z8','Z8'],[0x4bb7f8,'Kodak','Kodak'],
  [0x4bb804,'Ciallo','Ciallo'],[0x4bb814,'Nyan','Nyan'],[0x4bb820,'关闭电子快门声。','Sound off'],
  [0x4bb834,'电子快门声：原声。','Std sound'],[0x4bb848,'快门声：单声清响','Soft snd'],
  [0x4bb85c,'快门声：三连响','Triple'],[0x4bb86c,'快门声：Pentax ME','PENTAX ME'],
  [0x4bb888,'快门声：A92','A92'],[0x4bb898,'快门声：Z8','Z8'],[0x4bb8a8,'快门声：Kodak Brownie','Kodak Brownie'],
  [0x4bb8cc,'快门声音：Ciallo','Ciallo'],[0x4bb8e4,'电子快门声：Nyan。','Nyan'],
  [0x4bb8fc,'电子快门声','Sound'],[0x4bb908,'AF-ON','AF-ON'],[0x4bb914,'按下按钮触发相机对焦活动','Press for AF'],
],()=>3);
patchPool(0x4bb9ac,0x4bb9d0,[
  [0x4bb9ac,'低','L'],[0x4bb9b0,'中','M'],[0x4bb9b4,'高','H'],[0x4bb9b8,'允许','On'],[0x4bb9be,'电子快门音量','Volume'],
],()=>3);
transform(body,true).copy(patched,32);
const tail=32+len;
patched.writeUInt32LE(0,tail+28);
patched.writeUInt32LE((-sum32(patched.subarray(0,32))-sum32(body)-sum32(patched.subarray(tail,tail+32)))>>>0,tail+28);
if(!transform(patched.subarray(32,tail),false).equals(body)) throw Error('Roundtrip mismatch');
let offset=0,block=0;
while(offset<patched.length){
  const n=patched.readUInt32LE(offset+12),end=offset+64+n;
  const h=patched.subarray(offset,offset+32),t=patched.subarray(end-32,end);
  const enc=patched.subarray(offset+32,end-32);
  const plain=patched.readUInt16LE(offset+20)?transform(enc,false):enc;
  if((sum32(h)+sum32(plain)+sum32(t))>>>0!==0) throw Error('Block checksum '+block);
  if(block>0&&!patched.subarray(offset,end).equals(original.subarray(offset,end))) throw Error('Unexpected block change');
  offset=end;block++;
}
if(block!==5||offset!==patched.length) throw Error('Block layout');
fs.writeFileSync(output,patched);
fs.writeFileSync(output+'.json',JSON.stringify({input:hash(original),output:hash(patched),blocksVerified:block,changes},null,2));
console.log(output,hash(patched),changes.length,'string mappings, five block checksums verified');



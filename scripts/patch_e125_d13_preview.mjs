// E-M1 II D13 v1.6.0 Q-LUT quick-selection bitmap text patch.
import crypto from 'node:crypto';
import fs from 'node:fs';
import assert from 'node:assert/strict';
const base=0x60021020, helper=0x4c2b48, table=0x4c22e2, loop=table+46*5, rectangle=0xd57d11;
// Original small 5x7 glyphs; columns encoded low bit first.
const glyphs={
A:['01110','10001','10001','11111','10001','10001','10001'],B:['11110','10001','10001','11110','10001','10001','11110'],C:['01111','10000','10000','10000','10000','10000','01111'],D:['11110','10001','10001','10001','10001','10001','11110'],E:['11111','10000','10000','11110','10000','10000','11111'],F:['11111','10000','10000','11110','10000','10000','10000'],G:['01111','10000','10000','10111','10001','10001','01111'],H:['10001','10001','10001','11111','10001','10001','10001'],I:['11111','00100','00100','00100','00100','00100','11111'],J:['00111','00010','00010','00010','00010','10010','01100'],K:['10001','10010','10100','11000','10100','10010','10001'],L:['10000','10000','10000','10000','10000','10000','11111'],M:['10001','11011','10101','10101','10001','10001','10001'],N:['10001','11001','10101','10011','10001','10001','10001'],O:['01110','10001','10001','10001','10001','10001','01110'],P:['11110','10001','10001','11110','10000','10000','10000'],Q:['01110','10001','10001','10001','10101','10010','01101'],R:['11110','10001','10001','11110','10100','10010','10001'],S:['01111','10000','10000','01110','00001','00001','11110'],T:['11111','00100','00100','00100','00100','00100','00100'],U:['10001','10001','10001','10001','10001','10001','01110'],V:['10001','10001','10001','10001','10001','01010','00100'],W:['10001','10001','10001','10101','10101','11011','10001'],X:['10001','10001','01010','00100','01010','10001','10001'],Y:['10001','10001','01010','00100','00100','00100','00100'],Z:['11111','00001','00010','00100','01000','10000','11111'],
0:['01110','10001','10011','10101','11001','10001','01110'],1:['00100','01100','00100','00100','00100','00100','01110'],2:['01110','10001','00001','00010','00100','01000','11111'],3:['11110','00001','00001','01110','00001','00001','11110'],4:['00010','00110','01010','10010','11111','00010','00010'],5:['11111','10000','10000','11110','00001','00001','11110'],6:['01110','10000','10000','11110','10001','10001','01110'],7:['11111','00001','00010','00100','01000','01000','01000'],8:['01110','10001','10001','01110','10001','10001','01110'],9:['01110','10001','10001','01111','00001','00001','01110'],
'-':['00000','00000','00000','11111','00000','00000','00000'],'.':['00000','00000','00000','00000','00000','00100','00100'],'/':['00001','00001','00010','00100','01000','10000','10000'],':':['00000','00100','00100','00000','00100','00100','00000'],'@':['00100','00100','00100','00100','00100','00100','00100']};
const font=Buffer.alloc(46*5);for(let n=45;n<=90;n++){const rows=glyphs[String.fromCharCode(n)];if(!rows)continue;for(let x=0;x<5;x++)for(let y=0;y<7;y++)if(rows[y][x]==='1')font[(n-45)*5+x]|=1<<y;}
let pc,part;const code=new Map(),labels=new Map(),fixes=[];
const imm=v=>[v&255,v>>>8&255,v>>>16&255,v>>>24&255];
function start(at){part=[];code.set(at,part);pc=at;}function b(...xs){part.push(...xs);pc+=xs.length;}function label(n){labels.set(n,pc);}function branch(op,n){fixes.push([pc,n,1,part,part.length]);b(op,0);}function jump(n){fixes.push([pc,n,4,part,part.length]);b(0xdc,0,0,0,0);}function movD(r,v){b(0x80+5*r,v&255);}function cmpD(r,v){b(0xa0+5*r,v&255);}function store(r,o){b(0x42+4*r,o);}function load(r,o){b(0x58+r,o);}function movA(r,v){b(0xfc,0xdc+r,...imm(v));}
start(helper);label('entry');
// Save input coordinates, adjust horizontal position as in original overlay helper.
store(1,0x1c);b(0xfc,0xa5,...imm(0x6123b258),0xfc,0xc9,...imm(0x30004));branch(0xc9,'saveX');b(0x28,0xd8);label('saveX');store(0,0x18);b(0xf1,0xd0); // d0=glyph (from a0)
cmpD(0,124);branch(0xc9,'lower');movD(0,64);label('lower');cmpD(0,97);branch(0xc4,'range');cmpD(0,123);branch(0xc6,'return');b(0x28,0xe0);label('range');cmpD(0,45);branch(0xc4,'return');cmpD(0,91);branch(0xc6,'return');b(0x28,0xd3);movD(1,5);b(0xf2,0x44);movA(2,base+table);b(0xf1,0x62);movD(2,5);
// Rectangle arguments: height 3, visible palette 4, layer 1 (same as the working line).
movD(0,3);store(0,4);movD(0,4);store(0,8);movD(0,1);store(0,12);jump('column');label('return');b(0xdf,0xf0,0x40);
start(loop);label('column');b(0xf0,0x42);store(0,0x20);load(0,0x1c);store(0,0x24);movD(3,7);
label('row');load(0,0x20);b(0xf8,0xec,1);branch(0xc8,'skip');load(0,0x18);load(1,0x24);b(0x95,3,0x9c); // a1=3 width, a0=a3 drawing context
b(0xdd,...imm(rectangle-pc),0xf0,0x5c);
label('skip');load(0,0x20);b(0xf8,0xc4,1);store(0,0x20);load(0,0x24);b(0x28,3);store(0,0x24);b(0x2b,0xff);branch(0xc9,'row');b(0x49);load(0,0x18);b(0x28,3);store(0,0x18);b(0x2a,0xff);branch(0xc9,'column');b(0xdf,0xf0,0x40);
for(const [at,n,width,buf,i] of fixes){let d=labels.get(n)-at;assert(Number.isInteger(d));if(width===1){assert(d>=-128&&d<=127);buf[i+1]=d&255;}else buf.splice(i+1,4,...imm(d));}
for(const [at,buf] of code)console.log(at.toString(16),buf.length,'capacity',at===helper?0x4c2bb1-helper:0x4c240e-loop);assert(code.get(helper).length<=0x4c2bb1-helper);assert(code.get(loop).length<=0x4c240e-loop);



const src=process.argv[2], dst=process.argv[3];
if(!src||!dst||fs.existsSync(dst)||fs.existsSync(dst+'.json'))throw Error('Usage: node patch_e125_d13_preview.mjs SOURCE.BIN NEW_OUTPUT.BIN');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');const input=fs.readFileSync(src);assert(['d5ca2cb0edf053d66963d7cbeb72fb56ea7124401d0d601505dc015455cb66fc','c13577c71c4f2fd96a212aaeb9c780c2d2c09fb9fad4f8187d34e9ca94667014'].includes(hash(input)),'Wrong source firmware');
const lanes=[1,3,0,2,6,4,7,5,11,10,9,8,13,14,12,15];function transform(data,enc){const out=Buffer.alloc(data.length);for(let p=0;p<data.length;p+=16)for(let k=0;k<16;k++)if(enc)out[p+lanes[k]]=data[p+k]^255;else out[p+k]=data[p+lanes[k]]^255;return out;}
function sum32(data){let r=0;for(let p=0;p<data.length;p+=4)r=(r+data.readUInt32LE(p))>>>0;return r;}
const len=input.readUInt32LE(12),tail=32+len,before=transform(input.subarray(32,tail),false),body=Buffer.from(before);const end=0x4c240e;
assert.equal(before.subarray(0x4c22dd,table).toString('hex'),'dc437dffff');assert.equal(before.subarray(end,end+2).toString('hex'),'0000');assert.equal(before.subarray(helper,helper+8).toString('hex'),'4318471c42204624');assert.equal(before.subarray(0x4c2bae,0x4c2bb1).toString('hex'),'dff040');
// Older renderer is unreachable from confirmed active dispatcher. Verify direct absolute and rel32 references from outside the obsolete area.
for(let p=0;p<before.length-6;p++){if(p>=table&&p<end)continue;const abs=before.readUInt32LE(p);assert(!(abs>=base+table&&abs<base+end),`old absolute reference ${p.toString(16)}`);const op=before[p];if(op===0xdc||op===0xdd){const t=p+before.readInt32LE(p+1);assert(!(t>=table&&t<end),`old branch ${p.toString(16)}`);}}
// The only nearby apparent rel16 target is 0x4c5ddc, which is an immediate operand inside FC CC at 0x4c5ddb.
assert.equal(before.subarray(0x4c5ddb,0x4c5de1).toString('hex'),'fccc20c64063');
const callSites=[0x4c21f4,0x4c221b,0x4c2240,0x4c225b,0x4c227d];for(const at of callSites){assert.equal(before[at],0xdd);assert.equal(at+before.readInt32LE(at+1),helper);assert.equal(before.subarray(at+5,at+7).toString('hex'),'f040');}
const changes=[];function patch(at,bytes){assert(at>=0x28cfe0&&at+bytes.length<=0x55f7e0);bytes.copy(body,at);changes.push({offset:at,length:bytes.length});}patch(table,font);for(const [at,arr] of code){patch(at,Buffer.from(arr));}
const output=Buffer.from(input);transform(body,true).copy(output,32);output.writeUInt32LE(0,tail+28);output.writeUInt32LE((-sum32(output.subarray(0,32))-sum32(body)-sum32(output.subarray(tail,tail+32)))>>>0,tail+28);assert(transform(output.subarray(32,tail),false).equals(body));
let off=0,block=0;while(off<output.length){const n=output.readUInt32LE(off+12),end=off+n+64,encoded=output.subarray(off+32,end-32);const plain=output.readUInt16LE(off+20)?transform(encoded,false):encoded;assert.equal((sum32(output.subarray(off,off+32))+sum32(plain)+sum32(output.subarray(end-32,end)))>>>0,0);if(block>0)assert(output.subarray(off,end).equals(input.subarray(off,end)));off=end;block++;}assert.equal(block,5);assert.equal(off,output.length);for(let i=0;i<body.length;i++)if(body[i]!==before[i])assert(changes.some(c=>i>=c.offset&&i<c.offset+c.length));
fs.writeFileSync(dst,output);fs.writeFileSync(dst+'.json',JSON.stringify({input:hash(input),output:hash(output),changes,blocksVerified:block},null,2));console.log('Preview TEST4C SHA256',hash(output),'verified blocks',block);


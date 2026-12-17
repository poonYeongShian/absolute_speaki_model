import fs from 'fs';import zlib from 'zlib';
const check=(name,P,T)=>{ // P flat coords, T flat indices (already welded)
  const lo=[1e9,1e9,1e9],hi=[-1e9,-1e9,-1e9];for(let i=0;i<P.length;i++){const k=i%3;if(P[i]<lo[k])lo[k]=P[i];if(P[i]>hi[k])hi[k]=P[i]}
  const n=P.length/3,E=new Map();let vol=0,deg=0;const par=new Int32Array(n).map((_,i)=>i),f=x=>{while(par[x]!==x)x=par[x]=par[par[x]];return x};
  for(let t=0;t<T.length;t+=3){const v=[T[t],T[t+1],T[t+2]];if(v[0]===v[1]||v[1]===v[2]||v[0]===v[2]){deg++;continue}
    for(let k=0;k<3;k++){const a=v[k],b=v[(k+1)%3],key=a<b?a*n+b:b*n+a,d=a<b?1:-1;const e=E.get(key);if(e){e[0]++;e[1]+=d}else E.set(key,[1,d]);par[f(a)]=f(b)}
    const [a,b,c]=v.map(i=>[P[3*i],P[3*i+1],P[3*i+2]]);vol+=(a[0]*(b[1]*c[2]-b[2]*c[1])-a[1]*(b[0]*c[2]-b[2]*c[0])+a[2]*(b[0]*c[1]-b[1]*c[0]))/6}
  let bad=0,flip=0;for(const [c,d] of E.values()){if(c!==2)bad++;else if(d!==0)flip++}
  const S=new Set();for(let t=0;t<T.length;t++)S.add(f(T[t]));
  return{name,tris:T.length/3,verts:n,bad,flip,deg,shells:S.size,vol,lo,hi}};
const b=fs.readFileSync('print/export/chibi_nun_110mm_solid.stl'),n=b.readUInt32LE(80);
console.log('STL size ok:',b.length===84+50*n);
const M=new Map(),P=[],T=[];for(let i=0;i<n;i++)for(let k=0;k<3;k++){const o=84+50*i+12+12*k,key=b.toString('latin1',o,o+12);let id=M.get(key);if(id===undefined){id=P.length/3;M.set(key,id);P.push(b.readFloatLE(o),b.readFloatLE(o+4),b.readFloatLE(o+8))}T.push(id)}
const r=check('solid',P,T);console.log('STL',JSON.stringify({...r,vol_cm3:+(r.vol/1000).toFixed(2),size:r.hi.map((h,i)=>+(h-r.lo[i]).toFixed(3)),lowest:r.lo[2]}));
// 3MF: minimal zip reader
const z=fs.readFileSync('print/export/chibi_nun_110mm_assembly.3mf');let e=z.lastIndexOf(Buffer.from('PK\x05\x06','latin1')),cnt=z.readUInt16LE(e+10),p=z.readUInt32LE(e+16);const files={};
for(let i=0;i<cnt;i++){const m=z.readUInt16LE(p+10),cs=z.readUInt32LE(p+20),nl=z.readUInt16LE(p+28),x=z.readUInt16LE(p+30),c=z.readUInt16LE(p+32),lo=z.readUInt32LE(p+42),name=z.toString('utf8',p+46,p+46+nl);const s=lo+30+z.readUInt16LE(lo+26)+z.readUInt16LE(lo+28),d=z.subarray(s,s+cs);files[name]=m?zlib.inflateRawSync(d):d;p+=46+nl+x+c}
console.log('3MF entries',Object.keys(files));const xml=files['3D/3dmodel.model'].toString('utf8');console.log(xml.slice(0,260).replace(/\n/g,' '));
let parts=0,badp=[],vol=0;const groups=[];
for(const m of xml.matchAll(/<object\b([^>]*)>([\s\S]*?)<\/object>/g)){const nm=(m[1].match(/name="([^"]*)"/)||[])[1];
  if(m[2].includes('<mesh>')){const P=[...m[2].matchAll(/<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/g)].flatMap(v=>[+v[1],+v[2],+v[3]]),T=[...m[2].matchAll(/<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"/g)].flatMap(v=>[+v[1],+v[2],+v[3]]);const q=check(nm,P,T);parts++;vol+=q.vol;if(q.bad||q.flip||q.deg||q.vol<=0||T.some(i=>i>=P.length/3))badp.push([nm,q.bad,q.flip,q.deg,q.vol])}
  else groups.push(nm+':'+[...m[2].matchAll(/<component /g)].length)}
console.log('3MF parts',parts,'bad',badp,'groups',groups,'build',xml.match(/<build>[\s\S]*<\/build>/)[0].slice(0,200));

// Run with Node after replacing the model. Repack only the two embedded data blocks.
import { readFileSync, writeFileSync } from "node:fs";
const glb = readFileSync(new URL("../models/speaki.glb", import.meta.url));
const page = new URL("../index.html", import.meta.url);
const end = 20 + glb.readUInt32LE(12);
const doc = JSON.parse(glb.toString("utf8",20,end));
const bin = glb.byteOffset + end + 8;
if (glb.toString("ascii", 0, 4) !== "glTF" || doc.nodes.some(n=>n.matrix || n.rotation || n.scale) ||
    doc.bufferViews.some(v=>v.byteStride) || doc.meshes.some(m=>m.primitives.length!==1))
    throw Error("Expected the uncompressed, translation-only Speaki export.");
function attr(i) {
    const a=doc.accessors[i], v=doc.bufferViews[a.bufferView];
    const ArrayType={5126: Float32Array, 5123: Uint16Array, 5125: Uint32Array}[a.componentType];
    return new ArrayType(glb.buffer,bin+(v.byteOffset||0)+(a.byteOffset||0), a.count*(a.type==="SCALAR"?1:3));
}
const offsets=[];
function walk(i, base) {
    const n=doc.nodes[i], p=base.map((v,k)=>v+(n.translation?.[k]||0));
    if(n.mesh!=null) offsets[n.mesh]=p;
    for(const child of n.children||[]) walk(child,p);
}
doc.scenes[doc.scene||0].nodes.forEach(i=>walk(i,[0,0,0]));
const pieces=doc.meshes.map((m,i)=>{
    const part=m.primitives[0];
    const p=attr(part.attributes.POSITION), n=attr(part.attributes.NORMAL), idx=attr(part.indices);
    return {p,n,idx,offset:offsets[i],paint:/^(Cocoa ink|Milk glints|Black cherry|Cheek strokes|Strawberry)$/.test(doc.materials[part.material].name)};
});
const length=pieces.reduce((a,m)=>a+m.p.length/3,0), xyz=new Float32Array(length*3), normals=new Float32Array(length*3);
const triangles=new Uint32Array(pieces.reduce((sum,m)=>sum+(m.paint?0:m.idx.length),0));
let v=0, e=0;
for(const m of pieces) {
    for(let i=0;i<m.p.length;i++) xyz[v*3+i]=(m.p[i]+m.offset[i%3])*1000;
    normals.set(m.n,v*3);
    if(!m.paint) for(let i=0;i<m.idx.length;i++) triangles[e++]=m.idx[i]+v;
    v+=m.p.length/3;
}

// Bake soft self-shadowing from a sphere of parallel depth maps, in millimetres.
// The model itself stays byte-for-byte identical to the GLB on disk.
const size=768, scale=size/163, samples=96;
const depth=new Float32Array(size*size);
const u=new Float32Array(length), w=new Float32Array(length), z=new Float32Array(length);
const occ=new Float32Array(length), weights=new Float32Array(length);
function accumulate(k) {
    const ny=1-2*(k+.5)/samples, a=k*2.39996323, f=Math.sqrt(1-ny*ny);
    const co=Math.cos(a),si=Math.sin(a),nx=f*si,nz=f*co;
    for(let i=0;i<length;i++) {
        const X=xyz[i*3], Y=xyz[i*3+1]-50, Z=xyz[i*3+2];
        u[i]=size/2+scale*(X*co-Z*si);
        w[i]=size/2+scale*(Y*f-ny*(X*si+Z*co));
        z[i]=nx*X+ny*Y+nz*Z;
    }
    depth.fill(-1000);
    for(let t=0;t<triangles.length;t+=3) {
        const i=triangles[t], j=triangles[t+1], l=triangles[t+2];
        const ax=u[i], ay=w[i], bx=u[j], by=w[j], cx=u[l], cy=w[l];
        const x0=Math.ceil(Math.min(ax,bx,cx)), x1=Math.max(ax,bx,cx);
        const y0=Math.ceil(Math.min(ay,by,cy)), y1=Math.max(ay,by,cy);
        const det=(bx-ax)*(cy-ay)-(cx-ax)*(by-ay);
        if(Math.abs(det)<1e-7) continue;
        const dx=(cy-ay)/det, dy=(ax-cx)/det, ex=(ay-by)/det, ey=(bx-ax)/det;
        for(let y=y0;y<=y1;y++) {
            let b=(x0-ax)*dx+(y-ay)*dy, c=(x0-ax)*ex+(y-ay)*ey;
            for(let x=x0;x<=x1;x++,b+=dx,c+=ex) {
                if(b<0||c<0||b+c>1) continue;
                const h=z[i]+b*(z[j]-z[i])+c*(z[l]-z[i]);
                if(h>depth[y*size+x]) depth[y*size+x]=h;
            }
        }
    }
    for(let i=0;i<length;i++) {
        const facing=nx*normals[3*i]+ny*normals[3*i+1]+nz*normals[3*i+2];
        if(facing<.06)continue;
        const weight=facing*(1+.6*ny);
        weights[i]+=weight;
        const gap=depth[Math.round(w[i])*size+Math.round(u[i])]-z[i];
        if(gap*facing>.2)occ[i]+=weight*(.42+.58/(1+.045*gap));
    }
}
for(let k=0;k<samples;k++) accumulate(k);
for(let i=0;i<length;i++) occ[i]/=weights[i]||1;
for(let pass=0;pass<2;pass++) {
    const avg=new Float32Array(length), count=new Uint16Array(length);
    for(let i=0;i<triangles.length;i+=3) {
        const a=triangles[i], b=triangles[i+1], c=triangles[i+2];
        avg[a]+=occ[b]+occ[c];avg[b]+=occ[c]+occ[a];avg[c]+=occ[a]+occ[b];
        count[a]+=2;count[b]+=2;count[c]+=2;
    }
    for(let i=0;i<length;i++)if(count[i])occ[i]=.48*occ[i]+.52*avg[i]/count[i];
}
const ao=Buffer.from(occ.map(v=>Math.round(v*255)));
let html=readFileSync(page,"utf8");
for(const [id,payload] of [["model",glb],["occlusion",ao]]) {
    const tag='<script type="application/octet-stream" id="'+id+'">';
    const start=html.indexOf(tag), stop=html.indexOf("</script>",start);
    if(start<0||stop<0) throw Error("Missing data block: "+id);
    html=html.slice(0,start+tag.length)+payload.toString("base64")+html.slice(stop);
}
writeFileSync(page,html);
console.log("Packed",pieces.length,"meshes and",length,"vertex shading values.");

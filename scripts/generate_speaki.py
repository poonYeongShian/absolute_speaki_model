"""Build Speaki as an editable static figure with Blender 4.5 or its bpy module.

Run in a fresh Blender process. The generator clears the current scene and
replaces the selected files in models/ and previews/. Run from the project root.
    blender --background --python scripts/generate_speaki.py -- export hero
    blender --background --python scripts/generate_speaki.py -- views
    blender --background --python scripts/generate_speaki.py -- draft Front Side Rear Top

The first command writes the .blend, the standalone GLB and the portrait.
The second renders four views at the same scale. Drafts go into work/.
Model coordinates use the reference sheet's 590-unit height, with positive
Z up and the face towards negative Y. S converts those units to meters.
"""
from pathlib import Path
from math import *
import sys, os, time, bisect, json
import bpy, bmesh, mathutils
from mathutils import Vector as V
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'models'
PREVIEWS = ROOT / 'previews'
WORK = ROOT / 'work'
for folder in (MODELS,PREVIEWS):
    folder.mkdir(exist_ok=True)
args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
draft = 'draft' in args
if draft or not {'export', 'views'}.intersection(args):
    WORK.mkdir(exist_ok=True)
start = time.time()
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.name='Speaki | Petite'
scene.unit_settings.system='METRIC'
scene.unit_settings.length_unit='MILLIMETERS'
S=.100/590
def world(p): return (V(p)-V((0,66,0)))*S
def norm(v): return V(v).normalized()
def limit(x,a=0,b=1): return min(b,max(a,x))
def smooth(x): x=limit(x);return x*x*(3-2*x)
def spow(x,p): return copysign(abs(x)**p,x)
def mix(a,b,t): return a+(b-a)*t
def linear(x):
    x=x/255
    return x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4
def rgb(c): return tuple(linear(i) for i in bytes.fromhex(c))
def colmix(a,b,t): return tuple(mix(a[i],b[i],t) for i in range(3))
def coll(name,parent=None):
    c=bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c
fig=coll('Speaki')
FACE=coll('01   Face',fig)
EXP=coll('02   Expression',fig)
HAIR=coll('03   Vanilla hair',fig)
HOOD=coll('04   Veil and wimple',fig)
BOD=coll('05   Habit and bow',fig)
ARM=coll('06   Sleeves and hands',fig)
DRESS=coll('07   Skirt and skull',fig)
FEET=coll('08   Stockings and shoes',fig)
mats={}
def mat(key,name,color,rough=.54,metal=0,spec=.29,vc=False):
    m=bpy.data.materials.new(name);m.use_nodes=True
    m.diffuse_color=(*rgb(color),1)
    p=m.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=m.diffuse_color
    p.inputs['Metallic'].default_value=metal
    p.inputs['Roughness'].default_value=rough
    p.inputs['Specular IOR Level'].default_value=spec
    if vc:
        c=m.node_tree.nodes.new('ShaderNodeVertexColor');c.layer_name='Tint'
        c.location=(-500,255)
        m.node_tree.links.new(c.outputs[0],p.inputs['Base Color'])
    mats[key]=m
mat('face','Porcelain blush','FFE2D0',.63,0,.22,True)
mat('skin','Peach cream','FFDFCA',.60)
mat('ear','Inner ear','F1B5A5')
mat('hair','Vanilla','FFE5B1',.43,0,.35)
mat('hair2','Butter silk','FADDAB',.47)
mat('ink','Cocoa ink','48272D',.54,0,.14)
mat('eye','Black cherry','482831',.48,0,.10)
mat('shine','Milk glints','FFFCF9',.33,0,.25)
mat('rose','Cheek strokes','EC7D84',.65,0,.14)
mat('mouth','Strawberry','FF999E',.57,0,.16,True)
mat('hood','Blackcurrant veil','574455',.57,0,.29)
mat('hem','Aubergine edge','423245',.57)
mat('dress','Cassis habit','554156',.55)
mat('puff','Puff sleeves','5C465D',.51)
mat('lining','Plum lining','35263D',.6)
mat('lace','Ivory lace','FBF6FF',.59)
mat('sock','Pearl stockings','F3EBF1',.58)
mat('ivory','Bone china','FFFBF5',.48)
mat('shadow','Velvet ribbon','714353')
mat('gold','Gilt embroidery','EBB35F',.38,.28)
mat('bow','Honey satin','FFC469',.43,.09)
mat('apricot','Apricot trim','D9914E',.5)
mat('sole','Chocolate soles','4C3333',.55)
mat('boot','Mary Janes','614046',.45)
def obj_mesh(c,name,v,f,key,closed=True,cols=None,flip=False,sub=0):
    me=bpy.data.meshes.new(name)
    coords=[world(q) for q in v]
    if c in (ARM,FEET):
        for p in coords:p.z=max(0,p.z)
    me.from_pydata(coords,[],f)
    me.materials.append(mats[key]); me.update()
    if cols:
        col=me.color_attributes.new(name='Tint',type='FLOAT_COLOR',domain='POINT')
        col.data.foreach_set('color',np.array([(*a,1.) for a in cols],dtype=np.float32).ravel())
        me.color_attributes.active_color=col
    if closed:
        bm=bmesh.new();bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm,faces=bm.faces[:])
        bm.to_mesh(me);bm.free()
    elif flip: me.flip_normals()
    me.polygons.foreach_set('use_smooth',np.ones(len(me.polygons),dtype=bool))
    ob=bpy.data.objects.new(name,me);c.objects.link(ob)
    if sub:
        mod=ob.modifiers.new('Finish','SUBSURF');mod.levels=sub;mod.render_levels=sub
    return ob

# Cardinal splines through designed sections, including both endpoints.
def spline(rows,t,loop=False):
    n=len(rows);t=t%n if loop else limit(t,0,n-1)
    i=int(t);u=t-i
    a,b,c,d=[rows[j%n if loop else max(0,min(j,n-1))] for j in range(i-1,i+3)]
    p=-.5*u*(1-u)**2;q=u*u*(1.5*u-2.5)+1;r=u*(.5+u*(2-1.5*u));s=-.5*u*u*(1-u)
    return tuple(p*h+q*j+r*k+s*l for h,j,k,l in zip(a,b,c,d))
def sample(rows,steps=4,loop=False):
    return [spline(rows,i/steps,loop) for i in range((len(rows)-int(not loop))*steps+int(not loop))]
def lookup(rows,t):
    i=bisect.bisect_right([r[0] for r in rows],t)-1
    i=int(limit(i,0,len(rows)-2))
    a,b,c,d=rows[max(0,i-1)],rows[i],rows[i+1],rows[min(len(rows)-1,i+2)]
    u=limit((t-b[0])/(c[0]-b[0]))
    s=(c[0]-b[0])/(c[0]-a[0]);r=(c[0]-b[0])/(d[0]-b[0])
    q=smooth(u);v=u*(1-u)
    return tuple(mix(j,k,q)+v*((1-u)*s*(k-h)-u*r*(l-j)) for h,j,k,l in zip(a[1:],b[1:],c[1:],d[1:]))
def grid(c,name,rows,key,wrap=True,cap=True,cols=None,flip=False,sub=0,ring=False):
    n=len(rows[0]); m=len(rows)
    v=[p for row in rows for p in row]
    faces=[]
    for j in range(m-int(not ring)):
        a=j*n;b=((j+1)%m)*n
        for i in range(n-int(not wrap)):
            k=(i+1)%n
            faces.append((a+i,a+k,b+k,b+i))
    if cap and not ring:
        faces += [tuple(reversed(range(n))),tuple(range(n*(m-1),n*m))]
    return obj_mesh(c,name,v,faces,key,(cap or ring) and wrap,cols,flip,sub)
def loft(c,name,profile,key,fn,n=36,steps=3,sub=0):
    return grid(c,name,[[fn(*row,2*pi*j/n) for j in range(n)] for row in sample(profile,steps)],key,sub=sub)
def oval(c,name,center,r,key,rot=(0,0,0),power=1,n=36,m=24,transform=None):
    M=mathutils.Euler(rot).to_matrix()
    def pos(a,b):
        u=spow(cos(b),power)
        v=V(center)+M@V((r[0]*u*spow(cos(a),power),r[1]*u*spow(sin(a),power),r[2]*spow(sin(b),power)))
        return transform(v) if transform else v
    return grid(c,name,[[pos(2*pi*j/n,(i/m-.5)*pi) for j in range(n)] for i in range(1,m)],key)
def tube(c,name,path,r,key,n=12,steps=3,loop=False,axis=(0,0,1)):
    pts=[V(p) for p in sample(path,steps,loop)];rows=[]
    w=V(axis)
    for i,p in enumerate(pts):
        t=norm(pts[(i+1)%len(pts) if loop else min(i+1,len(pts)-1)]-pts[i-1 if loop or i else i])
        u=norm(t.cross(w))
        if u.length<.5:u=norm(t.cross(V((0,1,0))))
        w=norm(u.cross(t))
        d=r(i/(len(pts)-1)) if callable(r) else r
        rows.append([p+d*(w*cos(2*pi*j/n)+u*sin(2*pi*j/n)) for j in range(n)])
    return grid(c,name,rows,key,ring=loop)
def thick(ob,d,bevel=0):
    mod=ob.modifiers.new('Shell','SOLIDIFY');mod.thickness=d*S;mod.offset=-1;mod.use_even_offset=False
    if bevel:
        mod=ob.modifiers.new('Rolled edge','BEVEL');mod.width=bevel*S;mod.segments=3;mod.limit_method='ANGLE';mod.angle_limit=.55
    return ob
def medallion(c,name,line,center,key,pos,steps=4,rings=10,h=0,bulge=0,flip=False,tint=None):
    # A curved fan that follows the base surface. Winding is controlled in its local plane.
    line=sample(line,steps,True)
    if sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(line,line[1:]+line[:1]))<0:line.reverse()
    n=len(line);v=[pos(*center,h+bulge)];f=[];colors=[]
    if tint: colors.append(tint(*center))
    for j in range(1,rings+1):
        r=j/rings
        for i,(a,b) in enumerate(line):
            x=mix(center[0],a,r);z=mix(center[1],b,r)
            v.append(pos(x,z,h+bulge*(1-r*r)))
            if tint: colors.append(tint(x,z))
            k=1+n*(j-1)+i;l=1+n*(j-1)+(i+1)%n
            f.append((0,k,l) if j==1 else (k-n,k,l,l-n))
    return obj_mesh(c,name,v,f,key,False,colors,flip)
def ellipse(cx,cz,w,h,ang=0,n=16):
    return [(cx+w*cos(a)*cos(ang)-h*sin(a)*sin(ang),cz+h*sin(a)*cos(ang)+w*cos(a)*sin(ang)) for a in [2*pi*i/n for i in range(n)]]
# Head. Local landmarks in the facial plane, tilted very slightly to character left.
tilt=.089
def head(p):
    x,y,z=p
    return (x*cos(tilt)-(z-320)*sin(tilt)-4,y,320+x*sin(tilt)+(z-320)*cos(tilt))
faceSections=[
 (210.0,2,-65,-62,-60),(211,46,-100,-60,-12),(216,95,-131,-55,25),
 (224,132,-150,-51,61),(235,157,-164,-50,91),(252,178,-176,-48,115),
 (274,188,-181,-46,128),(293,188,-182,-43,136),(314,181,-178,-41,145),
 (340,170,-169,-19,148),(380,167,-167,-18,153),(425,163,-162,-36,141),
 (467,142,-142,-33,125),(494,108,-115,-29,95),(516,50,-75,-25,37),(520,4,-30,-25,-20)]
def front(x,z,co=None):
    rx,yf,yc,yb=co or lookup(faceSections,z)
    u=limit(abs(x)/rx)
    y=yc+(yf-yc)*sqrt(1-u**(2.34-.31*smooth((z-295)/46)))
    y-=9.0*exp(-((abs(x)-116)/52)**2-((z-283)/37)**2)
    y+=5.7*smooth((1.17-((x+4)/23)**2-((z-263)/36)**2)*1.3)
    y-=2.7*exp(-((x-3)/18)**2-((z-301)/9)**2)
    return y
def surface(x,z,b=0):return head((x,front(x,z)-b,z))
def skin():
    rows=[];colors=[]
    cream,blush,pink=rgb('FFDECA'),rgb('FF9FA2'),rgb('FFBAB2')
    for j in range(137):
        z=365-155*cos(pi*(j+.05)/136.1)
        co=lookup(faceSections,z)
        rx,yf,yc,yb=co;row=[]
        for i in range(224):
            a=2*pi*i/224;x=rx*sin(a)
            y=front(x,z,co) if cos(a)>=0 else yc-(yb-yc)*cos(a)
            row.append(head((x,y,z)))
            d=sqrt(((abs(x)-135)/54)**2+((z-276)/42)**2)
            k=colmix(cream,pink,.44*exp(-d*d*.65)) if cos(a)>0 else cream
            colors.append(colmix(k,blush,(.72+.22*exp(-d*d))*smooth((1.08-d)*5)*smooth((cos(a)+.04)*3)))
        rows.append(row)
    grid(FACE,'Cheeks and chin',rows,'face',cols=colors)
skin()
for s in [-1,1]:
    oval(FACE,'Ear',(s*170,12,329),(24,18,35),'skin',transform=head)
    oval(FACE,'Ear inset',(s*180,-3,330),(17,7,23),'ear',transform=head)
def paint(name,line,center,key='ink',h=.85,bulge=0,rings=12,tint=None):
    return medallion(EXP,name,line,center,key,surface,4,rings,h,bulge,tint=tint)
def spot(name,x,z,w,r,rot=0,key='shine',h=2.25,bulge=.15):
    paint(name,ellipse(x,z,w,r,rot),(x,z),key,h,bulge,7)
for s in [-1,1]:
    for j in range(3):
        spot('Flush',s*(109+24*j),279+[1,-2,2][j],2.35,9-.8*j,.15*s,'rose',.88,.18)
    # outer tear and inset
    spot('Tear rim',115*s,319,23.4,18.8,-s*.48,'ink',.86,.26)
    spot('Tear',115*s,319,17.9,13.7,-s*.48,'shine',1.36,.25)
left=[(-108,343),(-102,358),(-88,369),(-70,370),(-53,363),(-43,352),(-41,343),(-34,337),(-30,324),(-34,309),(-46,300),(-60,301),(-69,306),(-77,300),(-90,300),(-104,307),(-112,322),(-112,334)]
right=[(31,324),(33,344),(42,356),(53,361),(63,361),(70,371),(84,374),(101,369),(113,354),(117,338),(115,322),(103,311),(84,305),(64,304),(44,309)]
paint('Eye | left in portrait',left,(-72,334),'eye',1.91,.36,18)
paint('Eye | right in portrait',right,(77,336),'eye',1.91,.36,18)
for a in [(-57,354,18,10.8,-.70),(-70,343,7.5,6.1,-.32),(-89,318,13,12,-.6),(87,358,19,11.1,-.41),(79,343,6.9,5.7,-.52),(56,317,15,8.6,-.4)]:
    spot('Catchlight',*a,h=2.91,bulge=.46)
for s in [-1,1]:
    arch=[(x*s,z) for x,z in [(65,383),(72,390),(87,391),(102,386),(114,378),(118,372),(116,366),(110,367),(97,374),(85,378),(69,379),(63,379),(68,382)]]
    paint('Worried brow',arch,(93*s,382),'ink',1.1,.4)
    fold=[(x*s,z) for x,z in [(32,427),(52,417),(74,413),(88,414),(85,418),(66,421),(47,427),(33,433)]]
    paint('Brow tail',fold,(61*s,420))
outline=[(-23,284),(-11,289),(4,302),(17,295),(24,294),(25,290),(20,289),(18,270),(13,253),(5,237),(-6,229),(-17,229),(-25,235),(-29,250),(-28,270),(-26,281),(-30,281),(-31,284)]
paint('Open smile | edge',outline,(-6,267),'ink',.93,.17,22)
tongue=[(-21,282),(-9,287),(4,296),(15,290),(15,273),(11,256),(4,242),(-6,234),(-16,233),(-23,240),(-25,256)]
def pink(x,z):
    return colmix(rgb('FF979C'),rgb('A14751'),.14*smooth((z-240)/40)+.86*smooth((z-274+.020*(x-1)**2)/6.3))
paint('Strawberry smile',tongue,(-5,264),'mouth',1.67,.24,42,pink)


# The veil is one continuous surface. Its edge is a rising curve on the crown.
crown=[(sqrt(590-z),w,cy,fr,bk) for z,w,cy,fr,bk in [
 (590,0,6,6,6),(586,49,7,-43,54),(575,91,10,-86,100),
 (555,133,16,-128,144),(530,163,22,-156,174),(498,187,26,-178,202),
 (460,206,33,-192,225),(400,222,42,-199,247),(330,236,60,-205,263),
 (285,245,77,-206,277),(245,255,101,-205,293),(218,262,120,-195,305),(200,264,132,-188,312),(178,265,144,-178,318)]]
edge_z=[(-13,553.5),(0,555),(13,553.5),(29,549),(44,540),(58,524),(67,505),(72,480),(76,443),(81,391),(86,349),(94,303),(103,268),(115,241),(130,221),(150,208),(168,203),(180,202),(192,203)]
def rim_q(t):return sqrt(590-lookup(edge_z,abs(degrees((t+pi)%(2*pi)-pi)))[0])
def cap(t,q,co=None):
    w,cy,fr,bk=co or lookup(crown,q)
    a=cos(t)
    y=cy+mix(cy-bk,fr-cy,smooth(.5+a*3))*a
    return V((w*sin(t)*(1+.078*smooth((q*q-190)/147)),y,590-q*q))
def base(t,q):
    p=cap(t,q)
    dx=(cap(t+.001,q)-cap(t-.001,q))*500
    dy=(cap(t,q+.005)-cap(t,q-.005))*100
    return p,dx,dy,norm(dy.cross(dx))
def veil():
    rows=[]
    n=216
    for i in range(77):
        row=[]
        for j in range(n):
            t=2*pi*j/n;q=rim_q(t)*(.004+.996*i/76)
            row.append(cap(t,q))
        rows.append(row)
    f=[]
    for i in range(76):
        for j in range(n):
            a=i*n+j;b=i*n+(j+1)%n
            f.append((a,a+n,b+n,b))
    f.append(tuple(range(n)))
    ob=obj_mesh(HOOD,'Veil | continuous drape',[p for row in rows for p in row],f,'hood',False)
    thick(ob,11,3.4)
veil()
def along(t):
    q=rim_q(t)
    P,dx,dy,N=base(t,q)
    T=norm(dx+dy*((rim_q(t+.0005)-rim_q(t-.0005))*1000))
    return P,T,N,N.cross(T)
# Signed distance along the hem. All stitches and scallops are spaced by length.
dist=[(0,0.)]
for i in range(1,721):
    t=i*pi/720;a=dist[-1][1]
    dist.append((dist[-1][0]+(cap(t,rim_q(t))-cap(a,rim_q(a))).length,t))
half=dist[-1][0]
def edge_t(u):
    if u>half:u-=2*half
    return copysign(lookup(dist,abs(u))[0],u)
def edge_u(deg):return dist[round(deg*4)][0]
def oncap(u,v,lift=0):
    # Take short tangent steps across the curved cloth.
    t=edge_t(u);q=rim_q(t)
    p,T,N,W=along(t)
    count=max(1,ceil(abs(v)/14))
    for j in range(count):
        p,dx,dy,N=base(t,q)
        dv=norm(W-W.dot(N)*N)*v/count
        area=dy.cross(dx)
        t+=dy.cross(dv).dot(area)/area.length_squared
        q+=dv.cross(dx).dot(area)/area.length_squared
    p,dx,dy,N=base(t,q)
    return p+N*lift
def bandpos(u,v,lift):
    p,t,n,w=along(edge_t(u))
    return p-w*v+n*(lift-.003*v*v)
cut=edge_u(74.5)
def wimple():
    rows=[]
    for v,d in [(-9,-7.5),(-6,-3),(-2,-.8),(3,0),(12,.45),(22,.25),(25,-.3),(27,-2),(27.5,-4),(27,-7),(25,-10),(20,-11),(9,-12),(-2,-13),(-9,-12)]:
        rows.append([bandpos((2*j/112-1)*(cut+6),v,d) for j in range(113)])
    grid(HOOD,'Wimple | porcelain band',list(zip(*rows)),'lace')
wimple()
def cross(c,name,pos,key,w=21,h=23,b=5.7):
    # Shared vertices at the corners of the arms
    xx=[-w/2,-b/2,b/2,w/2];zz=[-h/2,-b/2,b/2,h/2]
    xy=[];f=[];ids={};k=3
    for a,r in [(0,1),(1,0),(1,1),(1,2),(2,1)]:
        for i in range(k):
            for j in range(k):
                face=[]
                for dx,dz in [(i,j),(i+1,j),(i+1,j+1),(i,j+1)]:
                    ij=(a*k+dx,r*k+dz)
                    if ij not in ids:
                        ids[ij]=len(xy)
                        xy.append(pos(mix(xx[a],xx[a+1],dx/k),mix(zz[r],zz[r+1],dz/k)))
                    face.append(ids[ij])
                f.append(face)
    ob=obj_mesh(c,name,xy,f,key,False)
    thick(ob,1.15,.34)
cross(HOOD,'Wimple | gold cross',lambda x,z:bandpos(x,17.3-z,1.65),'gold',29,21,8.7)
a0=edge_u(76)
span=half-a0
def trim():
    n=310
    rows=[]
    for j in range(4):
        row=[]
        for i in range(n+1):
            u=a0+2*span*i/n
            taper=.025+.975*smooth(min(i,n-i)/30)
            row.append(oncap(u,30+7.4*(j/3-.5)*taper,1.06))
        rows.append(row)
    thick(grid(HOOD,'Veil | gold piping',rows,'gold',False,False),1.8,.42)
    count=10
    for j in range(1,count*2):
        u=half+(j-count)*span/count
        ang=radians(9)*sin((j-count)*.83)
        cross(HOOD,'Veil | embroidered cross',lambda x,z:oncap(u+x*cos(ang)-z*sin(ang),56+z*cos(ang)+x*sin(ang),1.28),'gold',21,24,5.35)
    # Rounded piped lace extends under and behind the edge
    start=cut-1;count=29
    width=(half-start)*2/count
    rows=[]
    for j in range(count*12+1):
        u=start+j*width/12
        f=(j%12)/6-1
        d=9+16*sqrt(max(0,1-f*f))
        p,t,n,w=along(edge_t(u))
        rows.append([p-w*v+n*b for v,b in [(-20,-12),(-11,-8),(0,-5),(d*.56,-5.6),(d-2,-8),(d,-12),(d-2,-16),(d*.6,-21),(-4,-23),(-17,-20)]])
    grid(HOOD,'Veil | scalloped underlace',rows,'lace',sub=1)
trim()
print('Veil',time.time()-start,half,span,flush=True)


# Hair shell behind the head, fringe, temples and the long swept back.
def mane_section(z,rx,fr,cy,bk,a):
    return (rx*sin(a),cy-cos(a)*(cy-fr if cos(a)>0 else bk-cy),z)
loft(HAIR,'Bob | inner volume',[
 (209,60,55,98,118),(214,138,30,103,185),(224,188,14,107,224),
 (249,219,0,102,248),(285,221,-38,83,243),(336,210,-45,48,240),
 (389,204,-89,30,224),(430,194,-146,24,210),
 (458,188,-155,18,203),(485,179,-153,18,187),(512,160,-148,12,165),
 (537,137,-128,12,145),(555,108,-109,10,111),(570,73,-77,7,83),(576,23,-22,4,31)
 ],'hair2',mane_section,84,4)
def fringe_pos(x,z,w,y,d,slope,a):
    u=spow(sin(a),.65);v=spow(cos(a),.74)
    X=x+w*u
    return (X,y+d*(1-v)+33*smooth((z-501)/46)+.00238*X*X+.000000033*X**4,z+slope*u-1.6*u*u+2.4*(1-v))
def bang(name,path):
    x,z,w,y,d,k=path[-1]
    # short rounded bevel at the flat-cut end of each lock
    tip=[(x,z-4,w*.97,y+1,d*.93,k*.97),(x,z-6,w*.88,y+5,d*.71,k*.88),
        (x,z-6.9,w*.67,y+.55*d,d*.36,k*.67),(x,z-7,w*.4,y+.85*d,d*.12,k*.4)]
    loft(HAIR,name,path+tip,'hair',fringe_pos,40,4)
bang('Fringe | outer L',[(-79,526,17,-151,17,0),(-115,492,24,-175,24,4),(-143,443,25,-188,27,5),(-155,407,21,-199,29,3),(-157,384,18,-197,25,0)])
bang('Fringe | left sweep',[(-47,542,23,-149,18,-2),(-73,518,31,-170,22,3),(-99,481,37,-188,25,6),(-108,432,37,-202,28,5),(-114,402,31,-197,27,4),(-119,388,26,-191,23,4)])
bang('Fringe | part R',[(8,546,21,-138,12,0),(17,519,27,-164,22,2),(19,479,32,-189,24,2),(17,435,29,-195,23,3),(11,403,24,-192,19,3)])
bang('Fringe | center',[(-37,545,26,-142,16,1),(-47,517,35,-169,21,4),(-49,476,42,-197,23,5),(-50,433,35,-205,25,4),(-52,406,31,-195,23,4),(-53,390,26,-191,21,4)])
bang('Fringe | outer R',[(64,526,19,-150,15,0),(97,504,22,-170,25,-6),(123,465,23,-181,26,-5),(133,432,20,-191,26,-3),(133,409,17,-190,23,-1)])
bang('Fringe | right sweep',[(30,545,17,-138,16,0),(52,518,33,-166,25,-6),(67,482,36,-195,25,-3),(82,442,33,-198,26,-2),(91,412,26,-190,22,-1)])
def side_lock(name,s,sections):
    def pos(x,y,z,w,d,b,sl,a):
        u=spow(sin(a),.81);v=spow(cos(a),.76)
        return (s*(x+w*u),y+smooth((475-z)/115)*(18 if s>0 else 21)-d*v+b*u,z+sl*u)
    loft(HAIR,name,sections,'hair',pos,40,4)
for s in (-1,1):
    side_lock('Temple | outer strand',s,[
        (137,-39,475,26,34,18,-8),(168,-24,434,29,43,19,-5),
        (188,-14,365,31,49,23,-2),(199,1,297,29,56,19,0),(200,0,245,28,44,16,3),
        (193,-18,206,20,33,11,6),(181,-29,180,12,26,10,8),
        (178,-39,172,6,16,6,4),(177,-45,170,2,4,2,2)])
    if s<0:
        sections=[(101,-60,495,22,31,23,-7),(142,-72,461,29,39,20,-6),
        (161,-79,411,29,45,21,1),(167,-81,342,29,51,15,-1),
        (167,-78,280,28,55,10,0),(168,-74,224,24,39,9,1),(163,-76,190,20,31,9,1),
        (155,-84,171,13,22,6,3),(152,-90,167,7,11,4,2),(151,-92,166,2,3,1,1)]
    else:
        sections=[(96,-63,499,23,31,23,-4),(136,-72,463,31,38,21,-5),
        (160,-66,408,31,43,23,-4),(184,-57,340,26,44,18,1),
        (199,-52,278,22,46,10,1),(199,-57,225,22,40,10,6),
        (190,-62,190,20,34,9,9),(182,-70,172,14,26,7,7),
        (178,-77,165,8,15,4,3),(177,-80,164,2,4,1,1)]
    side_lock('Temple | face framing',s,sections)
def cheek_fill():
    for s in (-1,1):
        rows=[]
        for u in np.linspace(cut+50,edge_u(145),90):
            p,_,n,w=along(edge_t(u))
            radial=norm((p.x,p.y-65,0))
            row=[]
            fac=.45+.55*smooth((u-cut-50)/180)
            for i in range(28):
                a=2*pi*i/28
                v=p-radial*(52+29*cos(a))+V((0,0,10+fac*39*sin(a)))
                row.append((s*v.x,v.y,v.z))
            rows.append(row)
        grid(HAIR,'Bob | under veil',rows,'hair2')
cheek_fill()
# Tiny flick curling out of the bangs
loft(HAIR,'Little cowlick',[(112,-82,469,10,9),(137,-104,472,21,19),(154,-114,475,18,17),
    (167,-118,483,12,11),(177,-119,493,6,5),(183,-120,504,.8,.8)],'hair',
    lambda x,y,z,w,d,a:(x-.72*w*sin(a),y+d*cos(a),z+w*sin(a)),32,4)
# Sweep from the viewer's right temple around the back, opening above both shoes.
def fall(t,v,offset):
    a=radians(t)
    f=limit(v)
    rx=203+18*sin(f*pi*.89)-7*f
    ry=151+23*sin(f*pi*.8)
    x=rx*cos(a)+13*f+27*smooth((t-62)/45)*f
    y=86+ry*sin(a)+17*f
    x+=8*sin(f*pi)*cos(a)-28*f**6
    ztop=246+45*cos(a)
    zlow=-2+2*sin(a*8)
    return V((x+offset*cos(a),y+offset*sin(a),mix(ztop,zlow,f)))
def curtain():
    # Interlocking tufts shift around the curve, leaving a solid under-layer.
    for j,(a,b,lean,end) in enumerate([(-21,1,-6,9),(-5,21,1,1),(16,43,4,7),(36,65,6,1),(59,85,8,7),(80,103,12,2)]):
        rows=[]
        for v,w,d in [(0,.61,20),(.15,.74,29),(.32,.70,37),(.55,.65,37),(.74,.65,34),(.875,.63,32),(.946,.59,28),(.99,.47,22),(.998,.26,12),(1,.055,3)]:
            row=[]
            for i in range(36):
                u=spow(sin(2*pi*i/36),.87);k=spow(cos(2*pi*i/36),.78)
                t=(a+b)/2+lean*(v**3-.1)+u*(b-a)*w
                p=fall(t,v,d*k-15)
                p.z=max(.28,p.z+end+u*u*2.5+v**4*3*k)
                row.append(p)
            rows.append(row)
        grid(HAIR,'Train | lock %02d'%(j+1),rows,['hair','hair2'][j%2],sub=2)
    # Shorter locks arch over the exposed hip.
    for j in range(2):
        profile=[(-37-31*j,171,267,63,38),(-52-33*j,190,244,65,36),
            (-62-32*j,211,205,62,36),(-64-32*j,230,181,57,37),
            (-79-28*j,234,157+8*j,46,31),(-97-24*j,221,142+13*j,33,24),
            (-119-21*j,185,125+13*j,10,12)]
        loft(HAIR,'Nape | curl',profile,'hair2',lambda x,y,z,w,d,a:(x+w*sin(a),y+d*cos(a)-6*sin(a),z+7*sin(a)),40,4)
curtain()


def studio():
    setc=coll('Studio | hidden in viewport')
    setc.hide_viewport=True
    scene.render.engine='CYCLES'
    scene.cycles.samples=8 if draft else 40
    scene.cycles.use_denoising=True
    scene.cycles.use_adaptive_sampling=True
    scene.cycles.adaptive_threshold=.045 if draft else .022
    scene.cycles.max_bounces=5
    scene.cycles.diffuse_bounces=3
    scene.cycles.sample_clamp_indirect=4
    scene.cycles.use_light_tree=True
    scene.render.film_transparent=False
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGB'
    scene.render.resolution_percentage=100
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - High Contrast'
    wt=bpy.data.worlds.new('Skylight')
    wt.use_nodes=True;scene.world=wt
    bg=wt.node_tree.nodes.get('Background')
    bg.inputs[0].default_value=(.82,.85,1,1)
    bg.inputs[1].default_value=.48
    mat('floor','Studio • porcelain blue','BEDAE8',.72)
    # A seamless curved floor for every azimuth.
    floor=[(r,-.03) for r in [.1,600,920,1100]]
    floor+=[(1100+770*sin(t),769.97-770*cos(t)) for t in np.linspace(0,pi/2,36)[1:]]
    floor+=[(1870,1600),(1870,3400)]
    cyclo=grid(setc,'Cyclorama',[[(r*cos(t),r*sin(t),z) for t in np.arange(128)*pi/64] for r,z in floor],'floor',True,False,flip=True)
    cyclo.visible_shadow=True
    cyclo.visible_diffuse=True
    cyclo.visible_glossy=False
    nt=mats['floor'].node_tree
    geo=nt.nodes.new('ShaderNodeNewGeometry');geo.location=(-390,-120)
    tr=nt.nodes.new('ShaderNodeBsdfTransparent');tr.location=(0,-240)
    switch=nt.nodes.new('ShaderNodeMixShader');switch.location=(320,140)
    out=nt.nodes.get('Material Output');out.location=(560,140)
    nt.links.new(geo.outputs['Backfacing'],switch.inputs[0])
    nt.links.new(nt.nodes.get('Principled BSDF').outputs[0],switch.inputs[1])
    nt.links.new(tr.outputs[0],switch.inputs[2])
    nt.links.new(switch.outputs[0],out.inputs['Surface'])
    def point(o,target):
        o.rotation_euler=(world(target)-o.location).to_track_quat('-Z','Y').to_euler()
    def softbox(name,loc,size,power,color,target=(0,0,270)):
        d=bpy.data.lights.new(name,'AREA');d.shape='DISK';d.size=size*S;d.energy=S*S*power*1e6;d.color=color
        o=bpy.data.objects.new(name,d);setc.objects.link(o);o.location=world(loc);point(o,target)
    softbox('Key | silk',(-460,-690,1100),560,11.6,(1,.89,.79))
    softbox('Fill | right',(700,-310,510),600,3.95,(.78,.84,1.0))
    softbox('Rim | top',(-240,630,920),460,8.2,(.91,.92,1.0))
    softbox('Edge | silk',(630,475,730),420,8.5,(1,.86,.65))
    softbox('Bounce card',(0,-740,125),650,2.0,(1,.84,.76))
    cameras={}
    def shot(name,azimuth,pitch,width,target=(0,56,294),persp=0):
        d=bpy.data.cameras.new(name)
        cam=bpy.data.objects.new(name,d);setc.objects.link(cam)
        a=radians(azimuth);p=radians(pitch)
        v=V((sin(a)*cos(p),-cos(a)*cos(p),sin(p)))
        cam.location=world(V(target)+v*(persp if persp else 3500))
        point(cam,target)
        d.clip_start=S*8;d.clip_end=30000*S
        d.type='ORTHO';d.ortho_scale=width*S
        if persp:
            d.type='PERSP';d.lens=36*persp/width
        cameras[name]=cam
    shot('Portrait',-30,8.3,785,(-18,56,291),2550)
    shot('Front',0,0,692,(-2,50,295))
    shot('Side',-90,0,692,(0,82,295))
    shot('Reverse',90,0,692,(0,82,295))
    shot('Rear',180,0,692,(0,50,295))
    shot('Top',0,89.999,692,(0,82,290))
    shot('Half',-17,6,744,(-14,55,304),3100)
    shot('Other',33,11,758,(0,50,299))
    shot('Back45',-131,14,756,(0,80,293))
    shot('Low',-33,-20,780)
    scene.camera=cameras['Portrait']
    return cameras
def render(cameras,cam,res,fname):
    scene.render.resolution_x=scene.render.resolution_y=res
    scene.camera=cameras[cam]
    scene.render.filepath=str(fname)
    print('Rendering',cam,time.time()-start,flush=True)
    bpy.ops.render.render(write_still=True)
def previews():
    cams=studio()
    if 'Low' in args:bpy.data.objects['Cyclorama'].hide_render=True
    for cam in cams:
        if cam in args: render(cams,cam,640,WORK/(cam+'.png'))
    print('Done',time.time()-start,flush=True)
if 'head' in args:
    previews()
    sys.exit(0)


# Bent torso. The body axis runs back from the bib to the waistband.
def chest_section(y,x,z,w,d,t,a):
    return (x+w*spow(cos(a),.91),y+t*sin(a),z+d*spow(sin(a),.88))
bodice=[(-43,0,168,8,7,0),(-39,0,168,46,38,0),(-22,0,168,79,55,0),
       (8,-1,168,96,60,0),(42,-4,167,101,60,-4),(73,-11,164,95,57,-11),
       (107,-20,157,85,56,-11),(138,-37,149,77,55,-11),(162,-51,150,61,49,-11),(177,-56,150,41,36,-9)]
loft(BOD,'Bodice',bodice,'dress',chest_section,64,4)
oval(BOD,'Neck',(0,-5,211),(44,42,38),'skin')
def ruffle(c,name,position,count,w=16,h=7):
    rows=[]
    for j in range(count*10):
        a=2*pi*j/(count*10);u=(j%10)/5-1
        d=w+h*sqrt(max(0,1-u*u))
        rows.append([position(a,x,y) for x,y in [(-8,-4),(-6,3),(3,4),(d-3,3),(d,0),(d,-4),(d-3,-9),(-7,-12)]])
    return grid(c,name,rows,'lace',ring=True,sub=1)
def waist(a,u,v):
    return chest_section(65+u,-10-.23*u,164-.13*u,98-.24*u+v,58+v,-10,a)
ruffle(BOD,'Waist | frilled lace',waist,17,12,8)
def belt(a,u,v):
    return chest_section(100+u,-19-.36*u,159-.25*u,90-.38*u+v,56+v,-12,a)
for u in [-3,12]:
    tube(BOD,'Waist | gilt seam',[belt(t,u,1.8) for t in np.arange(40)*pi/20],3.3,'gold',12,2,True)
loft(BOD,'Sash',[(v,d) for v,d in [(-4,0),(-3,2),(2,3),(10,3),(13,2),(14,-4)]],'lining',
     lambda u,v,a:belt(a,u,v),48,2)
def bib(x,z,b=0):
    t=max(0,(173-z)/68)
    return V((x,-50-b+10*t*t+15*t**7+.0032*x*x,z))
def apron():
    rows=[]
    for z,w in [(220,63),(198,56),(178,51),(154,43),(135,34),(119,30),(111,28)]:
        rows.append([bib(w*i/16,z,1.3) for i in range(-16,17)])
    thick(grid(BOD,'Front | ivory scapular',rows,'lace',False,False,flip=True,sub=2),6,2)
    for s in [-1,1]:
        tube(BOD,'Scapular | welt',[bib(s*w,z,1.8) for z,w in [(220,63),(201,57),(160,44),(138,35),(120,30),(113,29)]],1.7,'hem',12,4,axis=(1,0,0))
        rows=[[bib(mix(-22,22,i/15),mix(117,137,i/15) if s>0 else mix(137,117,i/15),5+(s+1)*1.3)+V((0,0,j)) for i in range(16)] for j in [-3,0,3]]
        thick(grid(BOD,'Corset | crossing tape',rows,'gold',False,False),3.6,.98)
    medallion(BOD,'Collar | neckline',[(-28,220),(-20,203),(-9,195),(0,193),(12,197),(26,215),(0,230)],(0,211),'skin',bib,5,8,3)
apron()
def bow():
    for s in [-1,1]:
        # A pinched fold on either side of the knot.
        def shape(x,z,w,y,d,crease,a):
            f=spow(sin(a),.68);r=spow(cos(a),.68)
            return (s*x,y-r*d+crease*exp(-((f+.075)/.23)**2)*max(0,r),z+w*f)
        loft(BOD,'Ribbon | folded wing',[(4,168,7,-59,6,0),(14,168,13,-61,10,6),(28,168,20,-59,12,6.8),
          (41,169,23,-56,14,4.6),(46,169,21,-52,12,2.4),(47.8,169,17,-52,10,1.9),
          (48.4,169,9,-52,7,1),(48.7,169,3,-52,2,0)],'bow',shape,44,4)
    oval(BOD,'Ribbon | knot',(0,-65,168),(10,10.5,12),'bow',power=.64)
bow()
# Long puff sleeves and small planted hands
def arm(s):
    profile=[(222,81,20,15,18),(211,83,19,34,36),(190,85,18,46,49),
        (171,87,15,49,52),(153,86,12,44,46),(137,84,9,35,37),
        (119,83,6,34,35),(79,82,-3,32,33),(42,81,-11,30,31),(31,81,-13,29.5,30),(27,81,-14,27,27)]
    def section(z,x,y,w,d,a):
        return (s*(x+w*cos(a)),y+d*sin(a),z-(.15 if z<138 else .1)*d*sin(a))
    loft(ARM,'Sleeve',profile,'puff',section,52,4)
    loft(ARM,'Cuff',[(z,81,-14+(z-30)*.17,r,r) for z,r in [(41,28),(40,30.5),(38,31.4),(35,31.2),(23,30),(21,29),(20,27),(20,25)]],'lace',section,52,3)
    oval(ARM,'Palm',(81*s,-21,14),(25.2,24,14),'skin',(0.05,0,.07*s),.86)
    for i,(x,y,l,w) in enumerate([(67.5,-41,20.1,7.3),(80,-42,21.7,7.6),(92,-41,19.3,7.2),(103,-38,16.5,6.5)]):
        a=(i-1)*.10
        oval(ARM,'Fingertip', (s*x,y,8.4),(w,l,8.35),'skin',(.17,0,s*a),.84,24,16,
             lambda p:(p.x,p.y,max(p.z,.08)))
    oval(ARM,'Thumb',(s*60,-32,9.25),(8.8,18.5,9.2),'skin',(.12,0,-s*.87),.9,28,16,lambda p:(p.x,p.y,max(p.z,.08)))
for s in [-1,1]:arm(s)


# Flared skirt, star-like stitches and the skull-shaped brooch
skirt=[(63,-105,178,116,88),(69,-104,178,121,91),(76,-103,177,122,91),
       (97,-99,176,121,89),(134,-91,173,116,84),(164,-84,169,110,78),
       (188,-77,165,98,70),(207,-71,161,84,60),(222,-65,155,50,44),(231,-60,151,17,23)]
def skirtpoint(a,z,lift=0):
    x,y,rx,ry=lookup(skirt,z)
    f=cos(7*a+.35)*1.6+lift
    return V((x+(rx+f)*cos(a),y+(ry+f)*sin(a),z+18*sin(a+.3)-8*cos(a-.8)+5))
def skirt_geometry():
    rows=[]
    for z,r in [(66,-32),(65,-10),(65,-6),(66,-3),(68,-.6),(71,0)]+[(z,0) for z in range(73,232,4)]:
        rows.append([skirtpoint(i*pi/56,z,r) for i in range(112)])
    grid(DRESS,'Bell skirt',rows,'dress')
    ruffle(DRESS,'Petticoat | outer lace',lambda a,x,y:skirtpoint(a,65,-8+y+.1*x)-V((0,0,x-4)),19,14,10)
    def inner(a,u,d):
        p=skirtpoint(a,65,d-21)
        return p-V((0,0,u))
    ruffle(DRESS,'Petticoat | inner lace',inner,20,13,8)
    loft(DRESS,'Petticoat | apricot edge',[(0,-7),(2,0),(7,1),(13,1),(16,-5)],'apricot',lambda u,d,a:inner(a,u,d),80,3)
    for i in range(10):
        a=pi*.2*(i+.04)
        r=hypot(119*sin(a),86*cos(a))
        def place(x,z):
            alpha=.24*sin(a*2.5)
            return skirtpoint(a+(x*cos(alpha)-z*sin(alpha))/r,94+x*sin(alpha)+z*cos(alpha),1.3)
        cross(DRESS,'Skirt | gold cross',place,'gold',19,21,5.1)
skirt_geometry()
def skull():
    N=norm((-.75,-.62,.36))
    U=norm((.62,-.75,0));Z=N.cross(U)
    origin=V((-175,118,157))
    U,Z=cos(.43)*U-sin(.43)*Z,sin(.43)*U+cos(.43)*Z
    def space(x,z,d):
        return origin+(U*x+Z*z+N*d)*1.06
    def dome(x,z):return sqrt(max(.001,1-(x/46)**2-(z/45)**2))*29
    oval(DRESS,'Brooch | skull',(0,0,0),(46,29,45),'ivory',n=64,m=40,transform=lambda p:space(p.x,p.z,p.y))
    for x in [-13,0,13]:
        oval(DRESS,'Brooch | tooth',(x,2,-37+1.7*abs(x/13)),(8.15,14.7,15.1),'ivory',power=.65,n=24,m=22,transform=lambda p:space(p.x,p.z,p.y))
    for s in [-1,1]:
        ctr=(18.6*s,2+s*1.2)
        medallion(DRESS,'Brooch | eye socket',ellipse(*ctr,13.3,17,s*.23),ctr,'lining',lambda x,z,h:space(x,z,dome(x,z)+h),4,12,.82,.59)
skull()
# Folded shins, peeking stockings, shoes with a narrow white stripe and recessed sole line
def leg(side):
    offset=0 if not side else 84
    dy=0 if not side else -8
    def local(x,y,z):return (x+offset,y+dy,z)
    def plane(y,x,z,w,d,a):
        return local(x+w*spow(cos(a),.87),y,z+d*spow(sin(a),.87))
    prof=[(123,-132,57,8,9),(128,-135,54,26,26),(140,-140,51,36,39),
          (155,-144,49,41,46),(174,-150,46,42,46),(194,-158,43,41,43),
          (216,-169,40,39,40),(245,-185,38,37,37),(278,-201,38,34,35),(307,-210,38,31,33)]
    loft(FEET,'Stocking',prof,'sock',plane,52,4)
    oval(FEET,'Knee',local(-142,168,81),(44.6,46,52),'sock')
    ruffle(FEET,'Garter | picot',lambda a,u,d:local(-142+(45+d)*cos(a),169+(45+d)*sin(a),73-u*.74),12,8,6)
    def foot(t,x,w,d,a):
        k=spow(cos(a),.85)
        return local(x+w*k,t+5*k,37.3+(d-.74*exp(-(k/.12)**2))*spow(sin(a),.85))
    loft(FEET,'Shoe | upper',[(273,-201,32,33),(275,-202,35,35.6),(278,-203,35.9,36.4),
         (291,-208,36.6,36.4),(301,-212,36.7,36.6),(311,-216,36.3,36.9),
         (323,-219,35.7,36.6),(331,-220,32,34)],'boot',foot,56,3)
    loft(FEET,'Shoe | piping',[(281,-204,35,35.5),(282,-205,36.6,36.6),(284,-206,37.2,37.1),
        (290,-208,37.3,37.1),(292,-209,36.3,35.9)],'lace',foot,56,3)
    loft(FEET,'Heel | welt',[(294,-210,35,36),(296,-211,38.2,37),(300,-212,38.4,37.2),
        (304,-213,38,37.2),(310,-215,37,37)],'sole',foot,48,3)
    profile=[(302,-213,37,36),(309,-216,39,37),(327,-220,39,37),(337,-222,37,36.7),(341,-222,34,34)]
    loft(FEET,'Heel | sole',profile,'sole',foot,56,3)
    for s in [-1,1]:
        rows=[]
        for h,k in [(336,.99),(341,.97),(343,.91),(344,.85),(344.4,.65)]:
            rows.append([local(-222+35*k*spow(cos(a),.88),h+5*k*cos(a),37.3+s*(1.95+31.8*k*spow(sin(a),.81))) for a in [pi*i/24 for i in range(25)]])
        grid(FEET,'Heel | tread',rows,'boot',sub=1)
leg(0)
leg(1)



def prepare():
    """Give every mesh an individual pivot and parent each costume group."""
    def control(name,c,point,parent=None):
        ob=bpy.data.objects.new(name,None)
        c.objects.link(ob)
        ob.empty_display_type='PLAIN_AXES';ob.empty_display_size=.004
        if parent:
            ob.parent=parent
            ob.location=V(point)-parent.matrix_world.translation
        else:ob.location=point
        bpy.context.view_layer.update()
        return ob
    root=control('Speaki  |  100 mm',fig,(0,0,0))
    root['Description']='Static painted figure • 100 mm from the floor to the crown'
    headctrl=control('Head',fig,world((0,2,214)),root)
    for c,pos in [(FACE,(0,-45,323)),(EXP,(0,-165,315)),(HAIR,(0,50,402)),(HOOD,(0,25,540)),
                  (BOD,(0,45,165)),(ARM,(0,12,195)),(DRESS,(-70,170,169)),(FEET,(-98,158,65))]:
        name=c.name[5:]
        group=control(name,c,world(pos),headctrl if c in [FACE,EXP,HAIR,HOOD] else root)
        for o in c.objects:
            if o.type!='MESH':continue
            ctr=sum((V(q) for q in o.bound_box),V())/8
            o.data.transform(mathutils.Matrix.Translation(-ctr))
            o.parent=group
            o.location=ctr-group.matrix_world.translation
    bpy.context.view_layer.update()
    for o in fig.all_objects:
        o.select_set(False)
    return root
def setup_view(cams,res):
    scene.camera=cams['Portrait']
    scene.render.resolution_x=scene.render.resolution_y=res
    scene.render.filepath='//../previews/speaki-portrait.png'
    scene.render.use_file_extension=True
    scene.render.image_settings.color_mode='RGB'
    for area in bpy.context.screen.areas:
        if area.type!='VIEW_3D':continue
        sp=area.spaces.active
        sp.clip_start=.0001;sp.clip_end=50
        sp.overlay.show_overlays=False
        sp.shading.type='MATERIAL'
        sp.shading.color_type='MATERIAL'
        sp.shading.use_scene_world=False;sp.shading.use_scene_lights=False
        sp.shading.studiolight_rotate_z=.25
        sp.shading.studiolight_background_alpha=0
        sp.region_3d.view_rotation=scene.camera.rotation_euler.to_quaternion()
        sp.region_3d.view_location=world((-15,55,299))
        sp.region_3d.view_distance=.183
        sp.region_3d.view_perspective='ORTHO'
    bpy.context.preferences.filepaths.save_version=0
def write_files(out):
    cams=studio()
    root=prepare()
    setup_view(cams,1600)
    bpy.context.view_layer.objects.active=root
    root.select_set(True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'speaki.blend'),compress=True)
    for ob in fig.all_objects:ob.select_set(True)
    result=bpy.ops.export_scene.gltf(filepath=str(out/'speaki.glb'),export_format='GLB',use_selection=True,
        export_apply=True,export_animations=False,export_skins=False,export_morph=False,export_lights=False,
        export_cameras=False,export_texcoords=False,export_materials='EXPORT',export_vertex_color='MATERIAL',
        export_yup=True,export_extras=True)
    assert 'FINISHED' in result
    return cams
if __name__=='__main__':
    if 'export' in args:
        cams=write_files(WORK if draft else MODELS)
        if 'hero' in args:
            render(cams,'Portrait',1600,(WORK if draft else PREVIEWS)/'speaki-portrait.png')
    elif 'views' not in args:
        previews()


def orthographic_sheet():
    """Render four orthographic instances of the same geometry at identical scale."""
    cams=studio()
    bpy.data.objects['Cyclorama'].hide_render=True
    mat='Studio | hidden in viewport'
    # Soft light from a greater distance keeps the views consistently illuminated.
    for o in bpy.data.collections[mat].objects:
        if o.type!='LIGHT':continue
        o.location=V((0,0,.053))+4*(o.location-V((0,0,.053)))
        o.data.size*=4
        o.data.energy*=14.4
    w=scene.world.node_tree
    sky=w.nodes.get('Background')
    sky.inputs[1].default_value=.66
    mixsky=w.nodes.new('ShaderNodeMixShader')
    ray=w.nodes.new('ShaderNodeLightPath')
    white=w.nodes.new('ShaderNodeBackground')
    white.inputs['Color'].default_value=(.75,.89,1,1)
    white.inputs['Strength'].default_value=1.88
    w.links.new(ray.outputs[0],mixsky.inputs[0])
    w.links.new(sky.outputs[0],mixsky.inputs[1])
    w.links.new(white.outputs[0],mixsky.inputs[2])
    w.links.new(mixsky.outputs[0],w.nodes.get('World Output').inputs['Surface'])
    scene.collection.children.unlink(fig)
    layout=coll('Four views')
    for name,x,z,angle,tilt,cy in [('Front',-332,337,0,0,66),('Profile',332,337,90,0,74),
                                   ('Back',-332,-337,180,0,66),('Top',332,-337,0,90,74)]:
        o=bpy.data.objects.new(name+' plate',None)
        layout.objects.link(o);o.instance_type='COLLECTION';o.instance_collection=fig
        o.rotation_euler=(radians(tilt),0,radians(angle))
        o.location=S*V((x,(230 if z>0 else -230),295+z))-o.rotation_euler.to_matrix()@world((0,cy,295))
    cam=cams['Front']
    cam.location=world((0,-3750,295))
    cam.data.ortho_scale=1392*S
    scene.cycles.samples=6 if draft else 24
    scene.cycles.adaptive_threshold=.04
    render(cams,'Front',800 if draft else 1920,WORK/'Sheet.png' if draft else PREVIEWS/'speaki-views.png')
if __name__=='__main__' and 'views' in args:
    orthographic_sheet()


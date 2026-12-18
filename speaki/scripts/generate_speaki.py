"""Build Speaki as an editable static figure with Blender 4.5 or its bpy module.

Run in a fresh Blender process. The generator clears the current scene and
replaces the selected files in models/ and previews/. Run from the speaki folder.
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


# >>> REGION veil (veil, hem, wimple, trim)
# The wimple has its own fixed fitting curve. Its lower edge also locates
# the hidden roots of the fringe, independently of the drape above it.
brow=[(sqrt(590-z),w,cy,fr) for z,w,cy,fr in [
 (590,0,6,6),(586,49,7,-43),(575,91,10,-86),(555,133,16,-128),
 (530,163,22,-156),(498,187,26,-178),(460,210,33,-192),(400,228,42,-199)]]
band_z=[(-13,553.5),(0,555),(13,553.5),(29,549),(44,540),(58,524),(67,505),
        (72,480),(76,443),(81,395)]
def brow_q(t,line=band_z):return sqrt(590-lookup(line,abs(degrees(t)))[0])
def browpoint(t,q):
    w,cy,fr=lookup(brow,q)
    return V((w*sin(t),mix(cy,fr,cos(t)),590-q*q))
band_dist=[(0,0.)]
for i in range(1,321):
    t=i*pi/720;u,a=band_dist[-1]
    band_dist.append((u+(browpoint(t,brow_q(t))-browpoint(a,brow_q(a))).length,t))
def edge_u(deg):return band_dist[round(deg*4)][0]
def strap(t,v,lift,line=band_z):
    q=brow_q(t,line)
    dx=(browpoint(t+.001,q)-browpoint(t-.001,q))*500
    dy=(browpoint(t,q+.005)-browpoint(t,q-.005))*100
    n=norm(dy.cross(dx))
    w=n.cross(norm(dx+dy*((brow_q(t+.0005,line)-brow_q(t-.0005,line))*1000)))
    return browpoint(t,q)-w*v+n*(lift-.003*v*v)
def bandpos(u,v,lift):return strap(copysign(lookup(band_dist,abs(u))[0],u),v,lift)
def wimple():
    # The top tucks under the lip. Past the temple the strap narrows and runs
    # on out of sight behind the first petals.
    cut=edge_u(80);turn=edge_u(71)
    us=[-cut,-cut+2]+[mix(5-cut,cut-5,i/88) for i in range(89)]+[cut-2,cut]
    profile=[(-16,-9),(-15,-4),(-11,-1),(-4,0),(6,.5),(16,.52),(22,.3),
             (27,-.5),(29.5,-2.7),(29.5,-6.7),(27,-10),(22,-12),(8,-13),(-13,-13)]
    def at(u,v,d):
        k=smooth((abs(u)-turn)/(cut-turn))
        return bandpos(u,v*(1-.5*k),d-5*k-2.6*smooth((abs(u)-edge_u(58))/(turn-edge_u(58))))
    return grid(HOOD,'Wimple | porcelain band',[[at(u,v,d) for v,d in profile] for u in us],'lace',sub=1)
def surface(ob):
    ob=ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me=ob.to_mesh()
    tree=mathutils.bvhtree.BVHTree.FromPolygons(
        [v.co/S+V((0,66,0)) for v in me.vertices],[p.vertices[:] for p in me.polygons])
    ob.to_mesh_clear()
    return tree
porcelain=surface(wimple())
def onband(x,z):
    p,n,_,_=porcelain.find_nearest(bandpos(x,14-z,4))
    return p+.78*n
def cross(c,name,pos,key,w=21,h=23,b=5.7,k=3):
    # Shared vertices at the corners of the arms
    xx=[-w/2,-b/2,b/2,w/2];zz=[-h/2,-b/2,b/2,h/2]
    xy=[];f=[];ids={}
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
cross(HOOD,'Wimple | gold cross',onband,'gold',29,20,8.7)

# Cubic interpolation with continuous curvature. Reflect the meridians
# at the symmetry planes and use a natural spline from pole to hem.
def cubic(keys,values,mirror=False):
    x=np.array(keys);y=np.asarray(values,dtype=float)
    h=np.diff(x);n=len(x)
    m=np.diag(2*(h[1:]+h[:-1]),0)
    A=np.eye(n);A[1:-1,1:-1]=m
    i=np.arange(n-1)
    A[i[1:],i[1:]+1]=h[1:]
    A[i[:-1]+1,i[:-1]]=h[:-1]
    slopes=np.diff(y,axis=0)/h[:,None]
    rhs=np.zeros_like(y);rhs[1:-1]=np.diff(slopes,axis=0)
    if mirror:
        A[0,:2]=h[0]*np.array([2,1]);A[-1,-2:]=h[-1]*np.array([1,2])
        rhs[0]=slopes[0];rhs[-1]=-slopes[-1]
    c=np.linalg.solve(A,rhs)
    def at(t):
        j=np.clip(np.searchsorted(x,t)-1,0,n-2)
        u=((t-x[j])/h[j])[...,None];v=1-u
        return v*y[j]+u*y[j+1]+h[j][...,None]**2*((v**3-v)*c[j]+(u**3-u)*c[j+1])
    return at

wall=12
pole=590-wall
# Vertical patterns: radial runs from the crown at common heights.
# The side panels narrow below the shoulders, then sweep out, with
# the most pronounced kick on the bias towards the lower back corners.
# Their leading edges turn back in towards the hair.
levels=[578,574,562,542,517,482,440,385,335,288,247,215]
profiles=[
 (  0, 0,48,98,144,171,183,192,199,205,208,212,217),
 ( 30, 0,48,98,145,171,186,197,205,210,215,220,225),
 ( 50, 0,48,97,144,170,189,204,213,219,225,232,240),
 ( 63, 0,48,96,141,167,191,207,220,226,233,243,254),
 ( 75, 0,48,95,139,166,192,211,224,230,237,248,262),
 ( 90, 0,48,95,139,167,194,214,228,235,245,260,277),
 (110, 0,48,96,140,168,196,217,232,241,257,277,296),
 (135, 0,48,96,141,168,195,216,231,238,251,267,284),
 (158, 0,48,95,139,165,191,210,224,231,241,254,270),
 (180, 0,48,94,136,161,186,204,217,223,231,243,258)]
# Independent hem line: a tight turn at the pin, a longer diagonal fall
# along the cheeks and a shallow arc across the entire back.
edge_z=[(0,550),(20,548.5),(40,542.2),(55,529.1),(64,512.6),(68.4,498),(70.9,489),(72.4,479),
        (73.8,465),(75.2,446),(77.4,416),(81.6,366),(88,315),(96,275),(106,250),
        (118,239),(133,233),(153,230),(180,226)]
corner=69.6
def ease(x):
    x=np.clip(x,0,1)
    return x*x*(3-2*x)
def normals(sheet):
    # Outward normals of the half sheet, reflected across its two seams.
    s=np.concatenate((sheet[:,1:2]*[-1,1,1],sheet,sheet[:,-2:-1]*[-1,1,1]),axis=1)
    n=np.cross(np.gradient(sheet,axis=0),(s[:,2:]-s[:,:-2])/2)
    return n/np.linalg.norm(n,axis=2)[...,None]
def veil():
    az,radii=np.split(np.array(profiles),[1],axis=1)
    a,z=zip(*edge_z)
    hem=cubic(a,np.array(z)[:,None],True)
    around=cubic(az.ravel(),radii,True)
    up=cubic(np.sqrt(pole-np.array(levels)),np.eye(len(levels)))
    # Columns follow the crease beside the pinch. Behind it they fan back
    # as they leave the hem, so the rolled rim stays square to the steep edge.
    ts=np.concatenate([np.linspace(a,b,n,False) for a,b,n in
        [(0,46,16),(46,60,11),(60,66,10),(66,68.4,9),(68.4,70.2,21),(70.2,73,22),(73,77,10),(77,91,20),(91,119,20),(119,180,26)]]+[[180]])
    q0=np.sqrt(pole-hem(ts)[:,0])
    q=np.linspace(0,1,74)[:,None]
    q=.8+(q0-5/q0-.8)*(q-.10*np.sin(2*pi*q)/pi)
    q=np.vstack((q,q0))
    def pin(z):
        h=z-495
        return corner-.078*(h+np.hypot(h,6))/2
    a=ts+(pin(pole-q*q)-corner)*ease((ts-30)/35)*ease((110-ts)/36)
    a+=ease((ts-70)/4)*ease((139-ts)/55)*17*(1-np.exp(-(q0-q)/2.6))
    # Even the columns out before they meet at the crown.
    a=mix(np.linspace(0,180,len(ts)),a,ease(q/3.4))
    z=pole-q*q
    r=(around(a)*up(q)).sum(axis=2)
    r+=4.1*ease((573-z)/28)*ease((z-475)/50)*np.exp(-(a/35)**2)
    r+=1.2*ease((566-z)/35)*ease((z-470)/40)*np.exp(-((a-57)/11)**2)
    x=r*np.sin(np.radians(a))
    y=6+.15*q*q-r*np.cos(np.radians(a))
    sheet=np.stack((x,y,z),axis=2)
    # Carry the roll on a smooth inner wall. Cut the narrow channel into
    # the outer wall with the gauge so the offset normals never cross it.
    d=np.radians(a-pin(z))*r
    deep=ease((570-z)/62)
    flap=deep*ease((z-345)/140)*np.exp(-(np.maximum(d,0)/66)**2)
    d+=.012*np.maximum(495-z,0)**2
    base=2.2*flap*np.exp(-(np.minimum(d,0)/32)**2)
    rise=13.5*flap*ease((d+4.5)/23)
    sheet+=normals(sheet)*(base+rise)[...,None]
    soft=1.2+1.6*(1-deep)
    valley=8*deep*ease((566-z)/50)*np.exp((soft-np.hypot(np.minimum(d,0),soft))/6.6)
    k=np.maximum(d,0)/(3.55+1.65*(1-deep))
    t=wall-(base+valley+rise)*(1+k)*np.exp(-k)
    def ring(g):return np.hstack((g,g[:,-2:0:-1]))
    side=ring(sheet);side[:,len(ts):]*=[-1,1,1]
    m,n,_=side.shape
    v=[(0,6,pole)]+list(side.reshape((-1,3)))
    f=[(0,i+1,(i+1)%n+1) for i in range(n)]
    for j in range(m-1):
        for i in range(n):
            k=1+j*n+i;l=1+j*n+(i+1)%n
            f.append((k,k+n,l+n,l))
    ob=obj_mesh(HOOD,'Veil | outer shell',v,f,'hood',False)
    group=ob.vertex_groups.new(name='Wall gauge')
    for i,w in enumerate([1,*(ring(t)/wall).ravel()]):group.add([i],float(w),'REPLACE')
    mod=ob.modifiers.new('PVC wall','SOLIDIFY')
    mod.thickness=wall*S;mod.offset=1;mod.vertex_group=group.name
    mod=ob.modifiers.new('Rolled rim','BEVEL')
    mod.offset_type='PERCENT';mod.width_pct=42;mod.segments=5
    mod.limit_method='ANGLE';mod.angle_limit=.92;mod.use_clamp_overlap=False
    return ob,sheet[:,np.searchsorted(ts,corner):]
hood,sheet=veil()

# Follow the free edge by arc length, from the pinch to the middle of the
# back. Evaluate the finished shell once so that even the pointed ends of
# the braid fit the actual Solidify surface.
def hem_guide(ob,sheet):
    tree=surface(ob)
    p=sheet[-1];t=np.gradient(p,axis=0);t/=np.linalg.norm(t,axis=1)[:,None]
    n=np.cross(p-sheet[-4],t);n/=np.linalg.norm(n,axis=1)[:,None]
    u=np.concatenate(([0],np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))))
    half=u[-1];settle=66
    at=np.linspace(-60,half,round((half+60)/3)+1)
    rows=np.stack([np.interp(np.maximum(at,settle),u,c) for c in np.hstack((p,n)).T],axis=1)
    # Above the settled part of the edge, run straight on past the pinch.
    # Ease the trim through the join, and close the normals at the seam.
    i=np.argmin(abs(at-settle));slope=(rows[i+8,:3]-rows[i,:3])/(at[i+8]-at[i])
    rows[:,:3]+=np.minimum(at-settle,0)[:,None]*slope
    for _ in range(60):
        k=.25*ease((190-at[1:-1])/60)[:,None]+.04
        rows[1:-1]+=k*(rows[:-2]-2*rows[1:-1]+rows[2:])
    rows[-1,[0,3]]=0
    return tree,[(a,*r) for a,r in zip(at.tolist(),rows.tolist())],float(half)
cloth,guide,half=hem_guide(hood,sheet)
def along(u):
    s=1 if u<=half else -1
    u=min(u,2*half-u)
    x,y,z,a,b,c=lookup(guide,u)
    d=V(lookup(guide,u+1)[:3])-V(lookup(guide,u-1)[:3])
    if u>half-1:d=V((-1,0,0))
    t=norm((d.x,s*d.y,s*d.z));n=V((s*a,b,c));n=norm(n-t*n.dot(t))
    return V((s*x,y,z)),t,n,norm(n.cross(t))
def oncap(u,v,lift):
    p,t,n,w=along(u)
    hit,normal,_,_=cloth.ray_cast(p+w*v+60*n,-n)
    return hit+normal*lift

def trim():
    rows=[[],[],[]]
    n=364;start=-22
    for i in range(n+1):
        u=mix(start,2*half-start,i/n)
        taper=.1+.9*smooth(min(i,n-i)/24)
        for j,row in enumerate(rows):row.append(oncap(u,27-4*(1-taper)+3.15*(j-1)*taper,.83))
    thick(grid(HOOD,'Veil | gold piping',rows,'gold',False,False),1.48,.18)
    count=11
    for j in range(-count,count+1):
        u=half+j*(half-3)/count
        ang=radians(6)*sin(j*.83)
        cross(HOOD,'Veil | embroidered cross',lambda x,z:oncap(u+x*cos(ang)-z*sin(ang),
              45+z*cos(ang)+x*sin(ang),.78),'gold',15,18,4.4,k=2)
trim()

def petal(name,u,s,size,d,tilt,turn=0,lean=0,tip=False):
    # A pressed cushion with a D outline. The straight side hides under the
    # rim, the belly hangs low and the lower end laps over the next petal.
    p,t,n,w=along(u);t=s*t
    bend=(along(u-size/2)[0]+along(u+size/2)[0])/2-p
    rows=[]
    # One even curve from the thick rounded edge to the shallow dome.
    for r,h in [(.08,-8.6),(.47,-8.5),(.69,-7.8),(.83,-6.2),(.93,-4),(.982,-1.6),
                (1,.8),(.992,2.7),(.968,4.5),(.928,6.1),(.872,7.5),(.80,8.7),
                (.70,9.8),(.58,10.7),(.43,11.35),(.23,11.85),(.07,12)]:
        row=[]
        for j in range(40):
            a=2*pi*j/40
            x=cos(a);y=sin(a)
            x=(spow(x,.84)+.08*max(0,y)**2)*size/2*r
            y=mix(.35*d,d*y**.9 if y>0 else -9*(-y)**.5,r)
            x,y=x*cos(turn)-y*sin(turn),y*cos(turn)+x*sin(turn)
            f=2*x/size
            y+=5*f**6
            slant=tilt*f+lean*y
            if tip:
                y+=5*smooth(-f)
                slant+=1-14*(.5-.5*f)**2-.001*y*y
            row.append(p+t*x-w*y+n*(h-6.6+slant)+bend*f*f)
        rows.append(row)
    grid(HOOD,'Veil | ruffle petal '+name,rows,'lace')
def ruffles():
    sizes=[62,52,51,50,49,47,47]+[51]*6
    u=-2
    k=(half-u-26)/sum(sizes)
    for i,a in enumerate(sizes):
        a*=k;u+=a/2
        tilt=[3.45,4.2,4.2,4.2,4.2,4,3.6][i] if i<7 else 3.2
        lean=[.1,.025,-.03,-.06,-.17,-.26,-.25][i] if i<7 else -.17
        for s,side in ((1,'R'),(-1,'L')):
            petal('%s%02d'%(side,i+1),u if s>0 else 2*half-u,s,a+(6.5 if i<5 else 3.5)+sin(i*2.1),
                  [35.5,33.8,33][i] if i<3 else 34+sin(i*1.4),tilt,.025*sin(i*1.9),lean,i==0)
        u+=a/2
    petal('back',half,1,56,34,0,0,-.17)
ruffles()
# The underside is moulded shut: a recessed lining joins the cloth to the
# hair, so the gap behind the ruffle reads as a shadow and not as a hole.
def lining():
    rows=[]
    for j in range(121):
        u=mix(24,2*half-24,j/120)
        p,t,n,w=along(u)
        row=[]
        for v,r in [(15,0),(16,.35),(17.5,.7),(20,1),(25,1),(22.5,.7),(21,.35),(21,0)]:
            q=p+w*v+n*2
            a=atan2(q.x,q.y-40);b=V((196*sin(a),40+176*cos(a),q.z-6))
            row.append(q.lerp(b,r))
        rows.append(row)
    grid(HOOD,'Veil | moulded lining',rows,'hem')
lining()
print('Veil',time.time()-start,half,flush=True)
# <<< REGION veil


# Hair shell behind the head, fringe, temples and the long swept back.
def mane_section(z,rx,fr,cy,bk,a):
    return (rx*sin(a),cy-cos(a)*(cy-fr if cos(a)>0 else bk-cy),z)
loft(HAIR,'Bob | inner volume',[
 (209,60,4,38,118),(212,126,-19,21,167),(216,158,-31,18,197),(224,184,-43,24,224),
 (249,214,-60,39,248),(285,216,-71,45,243),(336,207,-72,35,240),
 (389,204,-89,30,224),(430,194,-146,24,210),
 (458,188,-155,18,203),(485,179,-153,18,187),(512,160,-148,12,165),
 (537,137,-128,12,145),(555,108,-109,10,111),(570,73,-77,7,83),(576,23,-22,4,31)
 ],'hair2',mane_section,84,4)
# Each cut is a pair of tip heights and the rise of the notch to its right.
# Sample the grooves more closely than the flats. Join front to back around
# the entire rim, rolling the two long edges and the lower lip into the cut.
def slab(name,key,cuts,shape,steps,roll,depth):
    n=len(cuts)
    knots=[0,.016,.036,.066,.11,.18,.28,.39,.5]
    knots+=[1-q for q in knots[-2:0:-1]]
    us=[j+t for j in range(n) for t in knots]+[n]
    profile=[(0,.19),(.08,.104),(.29,.043),(.61,.01),(1,0)]
    levels=[(t*roll,b) for t,b in profile]+[(mix(roll,1,j/steps),0) for j in range(1,steps+1)]
    w=len(us);m=len(levels);v=[];f=[]
    for rear in (False,True):
        for k,(t,b) in enumerate(levels):
            for i,u in enumerate(us):
                j=min(n-1,int(u));a=u-j
                l,r,h=cuts[j]
                z=mix(l,r,a)
                if j:
                    z+=(max(l,cuts[j-1][1])+cuts[j-1][2]-l)*limit(1-a/.15)**1.28
                if j<n-1:
                    z+=(max(r,cuts[j+1][0])+h-r)*limit(1-(1-a)/.15)**1.28
                # Radius on the outside corners, narrow scored lines inside.
                end=min(u,n-u)
                radius=max(0,1-end/.28)
                inset=.34*radius**3
                b0=mix(b,.5,2*inset)
                valley=exp(-(min(a,1-a)/.035)**2) if end>.5 else 0
                relief=(.9*4*a*(1-a)-depth*valley)*(1-.52*smooth(t))
                v.append(shape(u,t,z+6*radius**2,1-b0 if rear else b0,relief))
                p=len(v)-1
                if i and k:f.append((p-w-1,p-w,p,p-1))
    # Quad walls keep the curved end caps editable, even at the deep return.
    rim=list(range(w))+list(range(2*w-1,m*w,w))
    rim+=list(range(m*w-2,(m-1)*w-1,-1))+list(range((m-2)*w,0,-w))
    for a,b in zip(rim,rim[1:]+rim[:1]):
        f.append((a,b,b+m*w,a+m*w))
    return obj_mesh(HAIR,name,v,f,key)

# >>> REGION fringe (bangs and cowlick)
def fringe():
    # Left and right corners of each cut. Two deep parts frame the shorter pair.
    tips=[(-174,377,-141,375),(-137,377,-101,378),(-76,383,-27,388),
          (-16,397,22,401),(49,399,90,402),(93,400,120,399),(125,392,162,389)]
    # Junction (x,z), root x, and sweep on either side of the junction.
    seams=[(-177,417,-160,-10,-9),(-142,409,-114,-8,-12),(-84,405,-58,-5,-6),
           (-10,439,-4,6,2),(31,423,17,1,5),(90,428,63,8,10),
           (125,424,100,10,11),(165,429,155,10,5)]
    band=[tuple(bandpos(edge_u(i),27,-2)) for i in range(0,71,2)]
    def edge(i,x,z,t):
        a,h,r,b,c=seams[i]
        if t<1:return mix(x,a,t)+b*t*(1-t),mix(z,h,t)
        t-=1
        x=mix(a,r,t)+c*t*(1-t)
        return x,mix(h,lookup(band,abs(r))[1]+14,t)
    # Slight convexity across each flat, and side bevels inside the two deep Vs.
    relief=[(1.3,0,0),(2,0,-11),(2.8,10,0),(1.3,0,-10),(2.4,10,0),(1.4,0,0),(1.8,0,0)]
    v=[];back=[];f=[];rim=set()
    def quad(face):
        f.append(face)
        for a,b in zip(face,face[1:]+face[:1]):
            if (b,a) in rim:rim.remove((b,a))
            else:rim.add((a,b))
    # Weld each pair of edges from the apex of the V to the band.
    for j,(xl,zl,xr,zr) in enumerate(tips):
        bulge,bl,br=relief[j];right=[]
        for k,t in enumerate((0,.052,.2,.42,.64,.84,1,1.1,1.25,1.43,1.62,1.81,2)):
            l,h=edge(j,xl,zl,t);r,g=edge(j+1,xr,zr,t)
            row=[]
            for u in (0,.034,.13,.34,.62,.87,.966,1):
                if not u and j and t>=1:
                    row.append(prev[k]);continue
                arc=4*u*(1-u)
                corner=exp(-(min(u,1-u)/.043)**2)
                x=mix(l,r,u)+1.35*corner*(1-2*u)*(k==0)
                z=mix(h,g,u)+(1.8*corner-.65*arc)*(k==0)
                yr,top=lookup(band,abs(x))
                a=x+9-8*smooth(t/2)
                mid=431-12*smooth(abs(x)/160)
                y=-187+5*smooth((mid-z)/57)+.00215*a*a+.000000038*a**4
                y=mix(y,yr+4,max(0,(z-mid)/(top-mid))**2)
                d=1-smooth((t-1.03)/.78)
                groove=(2.8+4.5*smooth((t-.68)/.4))*corner
                # Carry the two open cuts upward as deep grooves over the brow paint.
                if j+round(u) in (2,4):groove+=10*exp(-((t-1)/.34)**2)*corner**.3
                y+=d*(groove-bulge*arc)+2.4*(k==0)
                row.append(len(v));v.append((x,y,z))
                back.append((x-.18*(x+9)+mix(bl,br,u)*max(0,1-t),y+57,z))
            if k:
                for i in range(len(row)-1):quad((last[i],last[i+1],row[i+1],row[i]))
            right.append(row[-1]);last=row
        prev=right
    # Roll the entire cut edge back into the face, including both walls of each V.
    n=len(v)
    v.extend(back)
    f.extend([tuple(i+n for i in reversed(q)) for q in f])
    lip={};rim=sorted(rim)
    for i,_ in rim:
        lip[i]=len(v);v.append(V(v[i]).lerp(V(back[i]),.105))
    for a,b in rim:
        f.extend([(a,b,lip[b],lip[a]),(lip[a],lip[b],b+n,a+n)])
    obj_mesh(HAIR,'Fringe | molded bangs',v,f,'hair',sub=1)
fringe()
# The tuft flattens into the temple, then turns up to a fine point.
loft(HAIR,'Little cowlick',[
    (105,-108,484,0,20,15,11),(120,-112,482,0,25,16,14),(133,-105,480,0,24,16,12),
    (145,-100,477,1,19,16,8),(158,-98,475,4,13,14,4),(170,-98,480,7,8,10,1),
    (177,-99,490,5.6,2.7,6.5,0),(178,-101,500,2,0,2.5,0),(177,-102,502,.45,0,.55,0)],'hair',
    lambda x,y,z,b,w,d,k,a:(x-b*sin(a),y+d*cos(a)+k*sin(a),z+w*sin(a)),24,3)
# <<< REGION fringe

# >>> REGION locks (side locks and back curtain)
def side_lock(s):
    # Sections run from the cheek around the leading edge to the nape.
    path=[
      (150,142,-113,164,-120,186,-84,201,-31),
      (171,146,-111,173,-117,197,-74,209,-18),
      (206,152,-106,183,-114,209,-67,214,-5),
      (253,158,-103,189,-111,213,-59,218,8),
      (294,159,-106,189,-113,215,-57,219,14),
      (345,149,-110,182,-118,207,-65,214,16),
      (400,139,-110,169,-118,196,-68,203,10),
      (452,129,-96,157,-109,181,-62,183,4),
      (483,118,-79,143,-93,162,-55,167,2),
      (512,107,-62,123,-73,140,-42,142,1)]
    def shape(u,t,tip,b,d):
        # Two softly bevelled points, with one narrow part between them.
        arc=abs(2*(u%1)-1)
        z=mix(tip+21*arc**2.22,506,t)
        u=spline([(0,),(1.02,),(1.82,),(2.42,),(3,)],2*u)[0]
        p=lookup(path,z)
        x,y=spline(list(zip(p[::2],p[1::2])),u)
        dx,dy=spline([(14,30),(30,32),(40,14),(37,-9)],u)
        slim=1-.68*smooth((z-372)/116)
        b=slim*mix(b,.45,.76*smooth((235-z)/82))
        shift=(7-3*smooth(u-1.5) if s<0 else 2)*smooth((z-285)/167)
        # Keep the trailing tip inside the silhouette of the brooch.
        if s<0:shift-=12*smooth((266-z)/72)*smooth((u-1.25)/1.1)
        return (s*(x+shift-dx*b+d*dx/40),y+dy*b-d*dy/40,z)
    slab('Temple | side lock','hair',[(161,158,8),(162,170,0)],shape,32,.026,2.45)
for s in (-1,1):side_lock(s)

def curtain():
    # Most locks fall straight down the side, then sweep across the back.
    # Upper and lower angles, then the inset under the scalloped hem.
    angles=[(-20,-19,0),(-6,-2,0),(15,19,0),(32,39,5),(54,63,15),
            (70,77,18),(84,94,10),(99,103,8),(108,116,18)]
    # Height, ellipse, centre, then the bend of the last locks over the hip.
    path=[(0,220,174,6,97,0,-1),(20,230,180,10,95,3,2),(62,235,185,14,94,0,9),
          (104,235,194,13,91,-23,11),(146,232,201,11,88,-62,4),(183,227,202,10,84,-104,-10),
          (222,219,191,9,79,-132,-29),(266,216,166,7,73,-118,-49),
          (310,204,152,3,64,-95,-35),(386,163,135,0,53,-64,-16)]
    def shape(u,t,tip,b,d):
        top,bottom,tuck=spline(angles,u)
        rise=5*abs(2*(u%1)-1)**3*(1+.8*sin(2*pi*u))
        z=mix(tip+rise,303+68*cos(radians(top)),t)
        turn=smooth(z/mix(230,133,smooth((u-2)/4)))
        a=radians(mix(bottom,top,turn))
        rx,ry,x,y,dx,dy=lookup(path,z)
        k=limit((u-5)/3)**2
        x+=24*smooth((degrees(a)-55)/48)+dx*k
        # Thin the return over the hip so the tucked curl clears the skirt.
        hem=smooth((z-105-29*k)/74)*smooth((298-z)/83)
        y+=dy*k-(tuck+10*k**4)*hem
        depth=67-40*smooth((u-4.8)/1.6)-15*smooth((u-6.3)/1.7)
        depth-=6*hem*smooth((u-6)/1.5)
        b=mix(b,.5,.21*smooth((65-z)/65))
        r=1.08*d+2.35*sin(pi*u)**2-depth*b
        return (x+(rx+r)*cos(a),y+(ry+r)*sin(a),z)
    ends=[(2,0,6),(0,0,5),(1,0,8),(0,1,6),(1,0,5),(0,0,8),(0,0,6),(0,1,0)]
    slab('Train | molded curtain','hair2',ends,shape,26,.04,2.65)
curtain()
# <<< REGION locks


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
    shot('Hair',0,2,516,(-4,-38,372))
    shot('Hair34',-38,6,534,(-10,-26,368))
    shot('HairR',41,4,534,(8,-26,368))
    shot('Front',0,0,692,(-2,50,295))
    shot('Side',-90,0,692,(0,82,295))
    shot('Reverse',90,0,692,(0,82,295))
    shot('Rear',180,0,692,(0,50,295))
    shot('Top',0,89.999,692,(0,82,290))
    shot('Half',-17,6,744,(-14,55,304),3100)
    shot('Other',33,11,758,(0,50,299))
    shot('Back45',-131,14,756,(0,80,293))
    shot('Low',-33,-20,780)
    # Close-ups of the planted hands and cuffs.
    shot('Hands',-24,14,330,(0,-22,34))
    shot('HandL',-62,12,180,(-82,-24,28))
    shot('HandR',58,12,180,(82,-24,28))
    # Angles of the mirrored product photos, then close-ups of the veil.
    shot('Photo1',-20,11,770,(-8,56,292),1900)
    shot('Photo2',44,12,800,(6,56,296),2100)
    shot('Photo3',-41,9,735,(-6,40,290),1700)
    shot('Temple',-62,14,330,(-165,-10,440))
    shot('TempleR',50,14,330,(165,-10,440))
    shot('Lace',-100,-8,400,(-190,130,290))
    shot('Crown',-28,38,600,(0,40,430))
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
def hand(s):
    # Two coplanar rings keep a flat sole after subdivision. The last hides in the cuff.
    # z, centre y, half width, front reach, back reach, slope
    profile=[(0,-22,20,22,20,0),(0,-22,27,30,28,0),(4,-22,31,33.5,32,0),
        (12,-20.5,31,33.5,33,0),(20,-16,29.5,28,29,.15),(31,-14,24,19,24,.15)]
    ca,sa=cos(.07),sin(.07)
    rows=[]
    for z,y,w,f,b,t in profile:
        rim=[(0,-f),(.71*w,-.76*f),(w,0),(.71*w,.71*b),
             (0,b),(-.71*w,.71*b),(-w,0),(-.71*w,-.76*f)]
        rows.append([(s*(81+ca*x-sa*(y+v+16)),-16+sa*x+ca*(y+v+16),z-t*v) for x,v in rim])
    return grid(ARM,'Hand',rows,'skin',sub=3)
def arm(s):
    profile=[(222,81,20,15,18),(211,83,19,34,36),(190,85,18,46,49),
        (171,87,15,49,52),(153,86,12,44,46),(137,84,9,35,37),
        (119,83,6,34,35),(79,82,-3,32,33),(42,81,-11,30,31),(31,81,-13,29.5,30),(27,81,-14,27,27)]
    def section(z,x,y,w,d,a):
        return (s*(x+w*cos(a)),y+d*sin(a),z-(.15 if z<138 else .1)*d*sin(a))
    loft(ARM,'Sleeve',profile,'puff',section,52,4)
    loft(ARM,'Cuff',[(z,81,-14+(z-30)*.17,r,r) for z,r in [(41,28),(40,30.5),(38,31.4),(35,31.2),(23,30),(21,29),(20,27),(20,25)]],'lace',section,52,3)
    hand(s)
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


"""Builds the scoreboard number font (5x7 dots) as a plain TrueType file. No libraries needed."""
import struct,sys
G={'0':"01110 10001 10001 10001 10001 10001 01110",'1':"00100 01100 00100 00100 00100 00100 01110",'2':"01110 10001 00001 00110 01000 10000 11111",'3':"01110 10001 00001 00110 00001 10001 01110",
'4':"00010 00110 01010 10010 11111 00010 00010",'5':"11111 10000 11110 00001 00001 10001 01110",'6':"01110 10000 10000 11110 10001 10001 01110",'7':"11111 00001 00010 00100 00100 00100 00100",
'8':"01110 10001 10001 01110 10001 10001 01110",'9':"01110 10001 10001 01111 00001 00001 01110",'%':"11001 11001 00010 00100 01000 10011 10011",
'-':"000 000 000 111 000 000 000",'+':"00000 00100 00100 11111 00100 00100 00000",'.':"0 0 0 0 0 0 1",':':"0 0 1 0 1 0 0",',':"0 0 0 0 0 1 1",'/':"00001 00001 00010 00100 01000 10000 10000",
'$':"00100 01111 10100 01110 00101 11110 00100"}
G['\u2212']=G['\u2014']=G['-'];G['\u2588']=" ".join(["11111"]*7)
P=128;D=54 # pitch, dot half-size
def glyph(rows):
    pts=[];ends=[]
    for y,r in enumerate(rows.split()):
        for x,c in enumerate(r):
            if c=='1':
                cx=x*P+P//2;cy=(6-y)*P+P//2
                # octagon of off-curve points gives a round dot
                k=int(D*.414)
                for dx,dy in((-k,D),(k,D),(D,k),(D,-k),(k,-D),(-k,-D),(-D,-k),(-D,k)):pts.append((cx+dx,cy+dy))
                ends.append(len(pts)-1)
    xs=[p[0] for p in pts];ys=[p[1] for p in pts]
    b=struct.pack('>5h',len(ends),min(xs),min(ys),max(xs),max(ys))+b''.join(struct.pack('>H',e) for e in ends)+struct.pack('>H',0)+bytes(len(pts))
    px=py=0;X=Y=b''
    for x,y in pts:X+=struct.pack('>h',x-px);Y+=struct.pack('>h',y-py);px,py=x,y
    b+=X+Y;b+=bytes(-len(b)%4);return b,len(pts),len(ends),min(xs),max(xs)
chars=sorted(G);glyf=b'';loca=[0];hm=[(640,0)];mp=mc=0;loca.append(0)
chars=[' ']+chars;loca.append(0);hm.append((384,0))
for c in chars[1:]:
    b,np_,nc,x0,x1=glyph(G[c]);glyf+=b;loca.append(len(glyf));w=len(G[c].split()[0]);hm.append(((w+1)*P,x0));mp=max(mp,np_);mc=max(mc,nc)
n=len(chars)+1;A,Ds=7*P,0
segs=[(ord(c),i+1) for i,c in enumerate(chars)];segs.append((0xffff,0));sc=len(segs);sr=2*(2**(len(bin(sc))-3));es=len(bin(sc))-3
sub=struct.pack('>7H',4,16+8*sc,0,2*sc,sr,es,2*sc-sr)+b''.join(struct.pack('>H',c) for c,_ in segs)+b'\0\0'+b''.join(struct.pack('>H',c) for c,_ in segs)+b''.join(struct.pack('>H',(g-c)&0xffff if g else 1) for c,g in segs)+b'\0\0'*sc
nm=[(1,'PE Dots'),(2,'Regular'),(4,'PE Dots'),(6,'PEDots')];st=b'';rec=b''
for i,t in nm:e=t.encode('utf-16-be');rec+=struct.pack('>6H',3,1,0x409,i,len(e),len(st));st+=e
T={b'cmap':struct.pack('>HHHHI',0,1,3,1,12)+sub,b'glyf':glyf,b'loca':b''.join(struct.pack('>I',o) for o in loca),
b'head':struct.pack('>IIIIHHQQhhhhHHhhh',0x10000,0x10000,0,0x5F0F3CF5,3,1024,0,0,0,0,768,A,0,8,2,1,0),
b'hhea':struct.pack('>IhhhHhhhhhhhhhhhH',0x10000,A,Ds,0,896,0,0,768,1,0,0,0,0,0,0,0,n),
b'hmtx':b''.join(struct.pack('>Hh',*h) for h in hm),b'maxp':struct.pack('>I14H',0x10000,n,mp,mc,0,0,1,0,0,0,0,0,0,0,0),
b'name':struct.pack('>3H',0,len(nm),6+12*len(nm))+rec+st,b'post':struct.pack('>IIhhIIIII',0x30000,0,-100,50,1,0,0,0,0),
b'OS/2':struct.pack('>HhHHHhhhhhhhhhhh10sIIII4sHHHhhhHHIIhhHHH',4,700,400,5,0,600,600,0,0,600,600,0,0,50,300,0,bytes(10),1,0,0,0,b'PEDT',64,32,0x2588,A,0,0,A,0,1,0,500,A,0,32,0)}
def cs(b):b+=bytes(-len(b)%4);return sum(struct.unpack('>%dI'%(len(b)//4),b))&0xffffffff
k=len(T);s2=16*2**(len(bin(k))-3);h=struct.pack('>I4H',0x10000,k,s2,len(bin(k))-3,16*k-s2);off=12+16*k;body=b'';d=b''
for t in sorted(T):b=T[t];d+=t+struct.pack('>3I',cs(b),off+len(body),len(b));body+=b+bytes(-len(b)%4)
f=h+d+body;adj=(0xB1B0AFBA-cs(f))&0xffffffff;i=f.index(b'head');o=struct.unpack('>I',f[i+8:i+12])[0]+8;f=f[:o]+struct.pack('>I',adj)+f[o+4:]
open(sys.argv[1],'wb').write(f);print(len(f))

"""WebGL2 renderer. Fixed-size output (1080 lines by default), HDR, physically based materials made in the shader (no image files),
two shadow maps (whole level baked once, surroundings redrawn live), ambient occlusion,
bloom, sun shafts and a ray-marched sea of cloud."""
from array import array
from math import sin, cos, tan, pi, sqrt, atan2, radians, floor
import random
from js import Float32Array, Uint8Array, Uint16Array
import soldier
from arsenal import GUNS, MUZZLE, model
import surfaces
from physics import Brush
from world import CREAM, BRASS, SLATE, MUSTARD, TEAM_COLOR, DARKWOOD, TIMBER, PLUM, STEEL, GRANITE, CLOTH, PAINT, ROCK, GLOW

SUN = (.600, -.505, .620)
NEAR_R = 1150.0            # half width of the live shadow map
FAR = 60000.0

COMMON = '''#version 300 es
precision highp float;precision highp int;precision highp sampler2DShadow;precision highp sampler2D;
const vec3 SUN=vec3(.600,-.505,.620);const vec3 SUNC=vec3(3.5,2.85,2.1);
uniform sampler2D nz;uniform float desert;
float hash(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float noise(vec2 p){vec2 i=floor(p),f=p-i;f=f*f*(3.-2.*f);return textureLod(nz,(i+f+.5)/256.,0.).r;}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*noise(p);p=p*2.03+17.3;a*=.5;}return s/.9375;}
vec3 air(vec3 d){float h=max(d.z,0.);
 vec3 c=mix(vec3(.80,.74,.67),vec3(.36,.55,.76),smoothstep(0.,.20,h));
 c=mix(c,vec3(.075,.20,.46),smoothstep(.10,.85,h));
 if(desert>.5){c=mix(vec3(.86,.77,.65),vec3(.50,.62,.74),smoothstep(-.01,.16,h));c=mix(c,vec3(.12,.27,.52),smoothstep(.08,.75,h));}
 float s=max(dot(d,SUN),0.);return c+vec3(1.,.72,.42)*(pow(s,6.)*.16+pow(s,48.)*.5);}
'''
TRI_V = '''#version 300 es
out vec2 q;void main(){q=vec2((gl_VertexID<<1)&2,gl_VertexID&2)*2.-1.;gl_Position=vec4(q,1.,1.);}'''
SKY_F = COMMON + '''in vec2 q;out vec4 o;uniform vec3 eye,F,R,U;uniform float t,floorZ,hq,sea;
float H(vec2 p,int n){p=p*.00015+vec2(t*.0016,0.);float s=0.,a=.56;
 float big=noise(p*.33+7.);for(int i=0;i<n;i++){s+=a*(1.-abs(2.*noise(p)-1.));p=p*2.13+vec2(31.7,11.3);a*=.47;}
 return s*mix(.40,1.30,smoothstep(.2,.8,big));}
vec3 water(vec3 d,float k,float s){vec2 p=eye.xy+d.xy*k;float f=exp(-k*.00009),g=exp(-k*.0006);
 vec2 e=vec2(18.+k*.004,0.);
 #define SW(p) (noise((p)*.0016+t*.10)*2.2+noise((p)*.0043-t*.17)+(noise((p)*.013+t*.4)*.42+noise((p)*.034-t*.6)*.16)*g)
 float a=SW(p);vec3 n=normalize(vec3((a-SW(p+e.xy))*62.*f/e.x*1.6,(a-SW(p+e.yx))*62.*f/e.x*1.6,1.));
 vec3 r=reflect(d,n);r.z=abs(r.z)+.02;float fr=.02+.98*pow(1.-max(dot(-d,n),0.),5.);
 vec3 deep=mix(vec3(.006,.030,.062),vec3(.016,.075,.105),smoothstep(1.4,3.,a)*.7);
 vec3 c=mix(deep,air(normalize(r)),min(fr,.7))+SUNC*pow(max(dot(normalize(r),SUN),0.),220.)*1.4*(.3+.7*f);
 return mix(air(normalize(vec3(d.xy,.02))),c,exp(-pow(k*.000020,1.35)));}
void main(){vec3 d=normalize(F+R*q.x+U*q.y);vec3 c=air(d);
 float s=max(dot(d,SUN),0.);c+=vec3(1.,.93,.8)*smoothstep(.99955,.9998,s)*40.;
 if(d.z>.015){vec2 p=d.xy/(d.z+.10)*1.5+vec2(t*.003,0.);
  float n=fbm(p*vec2(1.,1.9)),m=fbm((p+SUN.xy*.10)*vec2(1.,1.9));float a=smoothstep(.50+desert*.06,.78+desert*.12,n)*smoothstep(.015,.18,d.z);
  c=mix(c,vec3(1.25,1.15,1.05)*(.78+(n-m)*2.2)+vec3(1.,.8,.5)*pow(s,10.)*.5,a*.72);}
 float top=floorZ+650.,bot=floorZ-450.;
 if(sea>.5){if(d.z<-.0006)c=water(d,(floorZ-eye.z)/d.z,s);}
 else if(d.z<-.0008&&desert<.5){float t0=max(0.,(top-eye.z)/d.z),t1=min((bot-eye.z)/d.z,90000.);
  int N=hq>.5?44:18;float st=(t1-t0)/float(N),k=t0+st*hash(q*731.+t)*.9,pk=t0;bool hit=t0>=90000.;
  if(!hit){for(int i=0;i<N;i++){vec3 p=eye+d*k;if(p.z<bot+1100.*H(p.xy,3))break;pk=k;k+=st;}
   float a=pk,b=min(k,t1);for(int i=0;i<4;i++){float m=(a+b)*.5;vec3 p=eye+d*m;if(p.z<bot+1100.*H(p.xy,4))b=m;else a=m;}k=b;}
  else k=t0;
  vec2 p=eye.xy+d.xy*k;float e=50.+k*.012;int M=hq>.5?7:5;
  float h=H(p,M),hx=H(p+vec2(e,0.),M),hy=H(p+vec2(0.,e),M);
  vec3 n=normalize(vec3((h-hx)*1900./e,(h-hy)*1900./e,1.));
  float l=clamp(dot(n,SUN)*.8+.2,0.,1.),occ=smoothstep(.15,.85,h);
  float shade=1.-smoothstep(0.,.35,H(p+SUN.xy*900.,3)-h);
  vec3 cl=SUNC*.40*l*l*mix(.35,1.,shade)+mix(vec3(.11,.19,.32),vec3(.27,.37,.52),occ);
  cl+=vec3(1.,.72,.45)*pow(max(dot(d,SUN),0.),4.)*.25*(1.-occ*.5);
  vec3 hz=air(normalize(vec3(d.xy,.02)));
  c=mix(hz,cl,exp(-pow(k*.000026,1.4)));}
 o=vec4(c,0.);}'''
SWAY_V = '''vec3 sway(vec3 p,vec3 u,float t){int m=int(u.z+.5);if(m==30){float k=u.x;p+=vec3(sin(t*1.3+p.x*.011+p.y*.007)*7.+sin(t*3.7+u.y*1.7+p.x*.05)*2.2,cos(t*1.1+p.y*.012)*5.,sin(t*2.3+p.x*.02+u.y)*4.)*k;}
 else if(m==31){float k=u.x;p+=vec3(sin(t*1.7+p.y*.02)*3.,cos(t*1.5+p.x*.02)*3.,sin(t*2.4+p.x*.030+p.y*.018)*7.+sin(t*4.9+p.x*.07)*1.8)*k;}return p;}
'''
WORLD_V = '''#version 300 es
layout(location=0)in vec3 p0;layout(location=1)in vec3 n;layout(location=2)in vec3 c;layout(location=3)in vec3 u;
uniform mat4 VP,SH,SN;uniform float t;out vec3 w,N,C,uv,sf,sn,lo;
'''+SWAY_V+'''void main(){vec3 p=sway(p0,u,t);w=p;N=n;C=c;uv=u;lo=vec3(0.);
 if(u.z>199.){uv.z-=200.;lo=vec3(c.yz,1.);C=vec3(floor(c.x/65536.),mod(floor(c.x/256.),256.),mod(c.x,256.))/255.;}sf=(SH*vec4(p+n*9.,1.)).xyz*.5+.5;sn=(SN*vec4(p+n*2.2,1.)).xyz*.5+.5;gl_Position=VP*vec4(p,1.);}'''
INST_V = '''#version 300 es
layout(location=0)in vec3 p;layout(location=1)in vec3 n;
layout(location=4)in vec3 a;layout(location=5)in vec3 b;layout(location=6)in vec3 d;layout(location=7)in vec3 o;layout(location=8)in vec4 k;layout(location=9)in vec2 e;
uniform mat4 VP,SH,SN;out vec3 w,N,C,uv,sf,sn,lo;
void main(){lo=vec3(0.);w=a*p.x+b*p.y+d*p.z+o;N=normalize(a*n.x/dot(a,a)+b*n.y/dot(b,b)+d*n.z/dot(d,d));
 C=k.rgb;uv=vec3(e*30.,k.a>.5?4.:10.+floor(k.a*10.+.5));
 sf=(SH*vec4(w+N*9.,1.)).xyz*.5+.5;sn=(SN*vec4(w+N*1.4,1.)).xyz*.5+.5;gl_Position=VP*vec4(w,1.);}'''
SKIN_V = '''#version 300 es
layout(location=0)in vec3 p;layout(location=1)in vec3 n;layout(location=2)in vec3 c;layout(location=3)in vec4 b;
uniform mat4 VP,SH,SN;uniform vec4 J[48];uniform vec3 tint;out vec3 w,N,C,uv,sf,sn,lo;
vec3 at(int i,vec4 v){return vec3(dot(J[i*3],v),dot(J[i*3+1],v),dot(J[i*3+2],v));}
void main(){int i=int(b.y+.5),j=int(b.z+.5);w=mix(at(i,vec4(p,1.)),at(j,vec4(p,1.)),b.w);N=normalize(mix(at(i,vec4(n,0.)),at(j,vec4(n,0.)),b.w));
 C=c*(int(b.x+.5)==16?tint:vec3(1.));uv=vec3(n.x,n.y,b.x);lo=p;
 sf=(SH*vec4(w+N*9.,1.)).xyz*.5+.5;sn=(SN*vec4(w+N*1.2,1.)).xyz*.5+.5;gl_Position=VP*vec4(w,1.);}'''
PUFF_V = '''#version 300 es
layout(location=0)in vec4 a;layout(location=1)in vec4 b;uniform mat4 VP;uniform vec3 R,U;out vec2 k;out vec4 c;out vec3 w;
void main(){vec2 e=vec2(gl_VertexID&1,(gl_VertexID>>1)&1)*2.-1.;k=e;c=b;w=a.xyz+(R*e.x+U*e.y)*a.w;gl_Position=VP*vec4(w,1.);}'''
DUST_V = PUFF_V.replace('void main(){', '''uniform vec3 eye;uniform float clock;void main(){''').replace('c=b;w=a.xyz+', '''vec2 g=mod(vec2(a.x+clock*38.*(.6+b.x*6.),a.y+clock*9.)-eye.xy,1800.)-900.;
 c=vec4(.80,.66,.48,b.x*1.3*pow(max(0.,1.-max(abs(g.x),abs(g.y))/900.),.6));w=vec3(eye.xy+g,a.z-(eye.z>0.?0.:60.))+''')
PUFF_F = COMMON + '''in vec2 k;in vec4 c;in vec3 w;out vec4 o;uniform sampler2D dp;uniform vec3 eye;uniform vec2 px;uniform float t,hq;
void main(){float r=length(k);if(r>1.)discard;float n=fbm(k*2.2+w.xy*.011+c.a*9.+t*.15);float a=c.a*smoothstep(1.,.15,r)*(.35+1.1*n);
 float D=length(w-eye);a*=smoothstep(8.,70.,D);
 if(hq>.5){float z=texture(dp,gl_FragCoord.xy*px).r*2.-1.,y=gl_FragCoord.z*2.-1.;const float A=6.,B=60000.;a*=clamp((2.*A*B/(B+A-z*(B-A))-2.*A*B/(B+A-y*(B-A)))/40.,0.,1.);}
 o=vec4(c.rgb*(.8+.5*pow(max(dot(normalize(w-eye),SUN),0.),6.)),a);}'''
VOL_F = '''#version 300 es
precision highp float;precision highp sampler2DShadow;in vec2 q;out vec4 o;uniform sampler2DShadow map;uniform mat4 M;uniform vec3 lo,hi,dir;uniform float z,sun;
float at(vec3 p){vec3 s=(M*vec4(p,1.)).xyz*.5+.5;return texture(map,vec3(s.xy,s.z-.004));}
void main(){vec2 u=q*.5+.5;vec3 p=mix(lo,hi,vec3(u,z));if(sun>.5){float s=0.;vec3 c=(hi-lo)/vec3(128.,96.,16.);
  for(int i=0;i<27;i++)s+=at(p+(vec3(i%3,(i/3)%3,i/9)-1.)*c*.9);o=vec4(0.,s/27.,0.,0.);}
 else{float s=at(p);o=vec4(s*dir.z*sun*-1.,0.,0.,0.);}}'''
WORLD_F = COMMON + '''precision highp sampler2DArray;precision highp sampler3D;in vec3 w,N,C,uv,sf,sn,lo;out vec4 o;
uniform vec3 eye;uniform float t,floorZ,plain,volOn,hq,sea;uniform sampler2DShadow map,mapN;uniform sampler2DArray ta,tb;uniform sampler3D vol;uniform vec3 vlo,vhi;uniform sampler2DArray pics;uniform sampler2D lmap;uniform float own;
uniform vec4 lp[8];uniform vec3 lc[8];uniform vec4 fl;
const float SZ[10]=float[10](160.,96.,128.,192.,192.,104.,420.,96.,40.,52.);const float DP[10]=float[10](.55,1.1,1.0,2.0,1.5,.55,16.,1.5,.22,.22);
vec4 A,B;vec2 gx,gy;
void lay(int L,vec2 p){float s=1./SZ[L];A=textureGrad(ta,vec3(p*s,L),gx*s,gy*s);B=textureGrad(tb,vec3(p*s,L),gx*s,gy*s);}
vec2 dig(int L,vec2 p,vec3 v,float k){float s=1./SZ[L];vec2 st=v.xy/max(v.z,.28)*DP[L]/9.*k;float h=1.;vec2 c=p;
 for(int i=0;i<9;i++){float a=textureGrad(ta,vec3(c*s,L),gx*s,gy*s).a;if(a>=h){float b=h+1./9.,pr=textureGrad(ta,vec3((c+st)*s,L),gx*s,gy*s).a;float f=(a-h)/max(1e-3,(a-h)+(b-pr));return c+st*f;}c-=st;h-=1./9.;}return c;}
float line(float x,float w0){float f=abs(fract(x-.5)-.5),a=fwidth(x)+1e-5;return (1.-smoothstep(w0,w0+a*1.2,f))*clamp(w0*2.6/a,0.,1.);}
vec3 bump(vec3 n,float h){vec3 dx=dFdx(w),dy=dFdy(w),r1=cross(dy,n),r2=cross(n,dx);float det=dot(dx,r1);
 vec3 g=sign(det)*(dFdx(h)*r1+dFdy(h)*r2);return normalize(abs(det)*n-g);}
void main(){vec3 n=normalize(N);vec3 V=eye-w;float dist=length(V);V/=dist;if(dot(n,V)<0.&&plain<.5&&uv.z<9.)n=-n;
 vec3 c=pow(C,vec3(2.2));int m=int(uv.z+.5);float ro=.7,me=0.,h=0.,cav=1.,trans=0.;
 float near=1.-smoothstep(500.,2200.,dist);
 bool flat_=abs(n.z)>.6;vec3 Tn=flat_?vec3(1.,0.,0.):vec3(normalize(vec2(-n.y,n.x)+1e-5),0.),Bn=flat_?vec3(0.,1.,0.):vec3(0.,0.,1.);
 vec2 q=vec2(dot(w,Tn),dot(w,Bn));gx=dFdx(q);gy=dFdy(q);vec3 n0=n;float wet=0.;
 int ly=m==1?5:m==5?4:m==6?6:m==21?0:m==22?1:m==23?3:m==24?4:m==25?5:m==26?6:m==27?2:m==28?9:m==29?8:-1;
 vec3 tv=vec3(dot(V,Tn),dot(V,Bn),max(dot(V,n),.05));float dk=hq>1.5?1.-smoothstep(260.,620.,dist):0.;
 float big=fbm(w.xy*.0021+w.z*.004),mid=fbm(q*.017+3.);
 if(m==0){                                    // painted steel ramp plates
  float u=uv.x,v=uv.y,s=v*461.;vec2 id=vec2(floor(u/192.),floor(s/115.3));
  c=mix(c,vec3(dot(c,vec3(.33))),.10)*(.84+.18*hash(id));
  float ch=fract((u+abs(v-.5)*300.)/768.);
  float mark=step(.10,ch)*step(ch,.19)*step(.2,v)*step(v,.8);
  float w1=fbm(vec2(u,s)*.013),w2=fbm(vec2(u,s)*.075);
  c=mix(c,vec3(.72,.70,.64),mark*smoothstep(.72,.5,w2)*.85);
  float edge=smoothstep(.955,.975,v);c=mix(c,vec3(.80,.77,.70),edge);
  float seam=max(line(u/192.,.0045),line(s/115.3,.0075));
  vec2 rv=vec2(mod(u,192.),mod(s,24.)-12.);rv.x=min(rv.x,192.-rv.x)-9.;float rvt=smoothstep(3.6,2.2,length(rv))*(1.-smoothstep(.5,1.6,fwidth(s)+fwidth(rv.x)*.3));
  float wear=smoothstep(.70,.80,w1*.55+w2*.55+seam*.10)*(1.-.75*smoothstep(1500.,6000.,dist));
  float streak=noise(vec2(u*.11,s*.008))*noise(vec2(u*.031,3.))*(1.-v*.6);
  c*=1.-.55*smoothstep(.25,.6,streak);
  c=mix(c,vec3(.17,.075,.032)*(.6+.9*w2),smoothstep(.60,.72,w1*.5+w2*.5+seam*.12)*.7);
  c=mix(c,vec3(.42,.41,.40),wear*.8);me=wear*.9;
  ro=mix(.38+.35*w2,.34,wear)+.25*noise(vec2(u*.02,s*.6))-.1;cav=1.-.65*seam;
  h=(rvt*1.0-seam*.5-wear*.3+w2*.5)*near;}
 else if(m==7){                               // chalk-white ramp skin with a yellow foot and dark edges
  float u=uv.x,v=uv.y,a=fbm(vec2(u*.004,v*3.)),b=noise(vec2(u*.35,v*160.));
  c*=.90+.14*a+.05*b;c*=1.-.10*line(u/512.,.004);
  c=mix(c,vec3(.86,.55,.10)*(.85+.2*a),smoothstep(.30,.285,v));
  float e=max(smoothstep(.045,.037,v),smoothstep(.962,.970,v));c=mix(c,vec3(.045,.045,.043),e);
  c=mix(c,c*vec3(.80,.77,.70),smoothstep(.56,.72,noise(vec2(u*.006,v*2.))*.6+a*.4)*.35);ro=.52+.2*a;h=b*.10*near;}
 else if(m==8){                               // cast concrete: panel joints, tie holes, rain streaks
  vec2 p=q/vec2(256.,192.),k=abs(fract(p*vec2(2.,2.))-.5);float a=fbm(q*.006),b=noise(q*.35);
  float seam=max(line(p.x,.006),line(p.y,.008));float hole=smoothstep(.052,.040,length(k*vec2(1.33,1.)))*near;
  c*=.80+.30*a+.07*b;c*=1.-.28*seam-.35*hole;if(!flat_)c*=1.-.22*smoothstep(.35,.7,noise(vec2(q.x*.05,q.y*.002)));
  ro=.80;h=(b*.12-seam*.5)*near;cav=1.-.4*max(seam,hole);}
 else if(m==9)c*=.93+.12*mid;
 else if(m>=50){vec4 p=texture(pics,vec3(uv.xy,float(m-50)));if(p.a<.5)discard;c=pow(p.rgb,vec3(2.2));ro=.8;}   // a picture from the player's map file
 else if(m==2){                               // painted and bare metal fittings
  float w1=fbm(q*.02),w2=fbm(q*.11);float seam=max(line(q.x/128.,.006),line(q.y/128.,.006));
  c=mix(c,vec3(dot(c,vec3(.33))),.15)*(.70+.4*w1);
  float rust=smoothstep(.58,.72,w1*.5+w2*.5+seam*.08);c=mix(c,vec3(.15,.065,.03)*(.6+w2),rust*.7);
  ro=.42+.4*w2;me=.35*(1.-rust);cav=1.-.6*seam;h=(w2*.6-seam*.5)*near;}
 else if(m==3){                               // canvas
  float f=fbm(q*.012+3.),wv=noise(q*vec2(1.6,.2))*.5+noise(q*vec2(.2,1.6))*.5;
  c=mix(c,vec3(dot(c,vec3(.33))),.12)*(.78+.3*f)*(.93+.14*wv);ro=.88;trans=.45;h=(f*14.+wv*.3)*near;}
 else if(m==20){                              // ground: sand drifting over paving and gravel
  vec2 p=q;if(dk>.01)p=dig(uv.x>.5?3:7,q,tv,dk);
  lay(3,p);vec4 A3=A,B3=B;lay(7,p*1.0+31.);vec4 A7=A,B7=B;lay(2,q);
  vec2 r=mat2(.8,-.6,.6,.8)*q*.37;vec2 kx=gx,ky=gy;gx*=.37;gy*=.37;lay(2,r);vec4 As=A,Bs=B;gx=kx;gy=ky;lay(2,q);A=mix(A,As,.45);B=mix(B,Bs,.4);
  float g=smoothstep(.30,.62,uv.y+.3*(mid-.5));A7=mix(A,A7,g);B7=mix(B,B7,g);
  float sandH=.30+.75*(1.-uv.x)+.45*(mid-.5)+.10*A.a;float k=smoothstep(-.10,.12,A3.a-sandH);
  A=mix(A7,A3,k);B=mix(B7,B3,k);c*=A.rgb*1.22*mix(vec3(1.),vec3(.90,.95,1.0),k);c*=.80+.36*big;h=0.;}
 else if(m==32){                              // water
  vec2 e=vec2(.6,0.);
  #define WV(p) (noise((p)*.11+t*.7)+.6*noise((p)*.23-t*.9)+.3*noise((p)*.6+t*1.7))
  float a=WV(w.xy);n=normalize(vec3(a-WV(w.xy+e.xy),a-WV(w.xy+e.yx),2.6));ro=.06;c*=.55;}
 else if(ly>=0){vec2 p=q;if(dk>.01&&ly!=6)p=dig(ly,q,tv,dk);lay(ly,p);
  if(m==21){                                  // plaster worn back to the bricks underneath
   vec4 A0=A,B0=B;lay(1,p);float low=smoothstep(95.,0.,w.z)*.16;float chip=smoothstep(.645,.665,fbm(q*.013+big*3.)+low+.16*(A0.a-.5)+.07*(fbm(q*.13)-.5));
   float rim=smoothstep(.60,.65,fbm(q*.013+big*3.)+low+.10*(A0.a-.5))*(1.-chip);
   vec3 k0=c*A0.rgb*1.28*(1.-.25*rim),k1=vec3(.62,.44,.30)*A.rgb*1.35;c=mix(k0,k1,chip);A=mix(A0,A,chip);B=mix(B0,B,chip);B.a*=1.-.4*rim;
   float run=noise(vec2(q.x*.09,q.y*.006))*noise(vec2(q.x*.021,2.));c*=1.-.45*smoothstep(.28,.62,run);
   c*=mix(vec3(1.),vec3(.70,.60,.48),smoothstep(46.,2.,w.z+26.*(mid-.5)));}
  else c*=A.rgb*(m==1?1.5:1.32);
  if(m==1){c=mix(c,vec3(dot(c,vec3(.33))),.25);}
  if(m==28)c=A.rgb*mix(vec3(1.),pow(C,vec3(1.1))*1.25,.55);
  if(ly==6){c*=.70+.6*fbm(vec2(w.z*.011,q.x*.0009));if(desert<.5)c=mix(c,vec3(.075,.10,.035)*(.6+mid),smoothstep(.15,.6,n.z+mid*.5-.1)*.8);}
  if(n0.z>.6&&desert>.5&&m!=27&&m!=29&&m!=28){float d=smoothstep(.52,.72,mid+.25*(1.-A.a))*.75;c=mix(c,pow(vec3(.87,.72,.52),vec3(2.2))*.82,d);B.b=mix(B.b,.97,d);}
  c*=.82+.34*big;}
 else if(m==30){ro=.62;trans=.45;c*=(.55+.35*noise(w.xy*.3))*vec3(.9,1.,.75);}
 else if(m==31){lay(8,uv.y>0.||uv.x>0.?q*1.0:q);c*=A.rgb*1.35*(.80+.35*fbm(q*.02));ro=.92;trans=.75;}
 else if(m==14||m==18){                       // uniform: printed cloth with a woven surface and folds
  vec3 l=lo;float a=fbm(l.yz*.30+l.x*.21)+fbm(l.xz*.34+7.)-1.,b=fbm(l.yz*.62+l.x*.33+4.)+fbm(l.xz*.55+3.)-1.;
  if(m==14){vec3 base=c;c=mix(c,base*vec3(.50,.47,.44),smoothstep(.02,.07,a));c=mix(c,base*vec3(1.55,1.48,1.36),smoothstep(.10,.15,b));c=mix(c,base*vec3(.24,.22,.21),smoothstep(.17,.21,b-a*.5)*.9);}
  else c*=.75+.5*step(.5,fract(l.z*.55+l.y*.12+a*.4));
  float wv=sin(l.z*120.)*sin((l.x+l.y)*120.);float cl=1.-smoothstep(30.,80.,dist);c*=1.+.12*wv*cl;
  float fold=noise(vec2(l.y*.55+l.x*.5,l.z*.95+a*2.))+.5*noise(vec2(l.y*1.3-l.x,l.z*1.9));h=(fold*.55+wv*.003*cl)*(1.-smoothstep(200.,900.,dist));c*=.82+.26*fold;ro=.93;}
 else if(m==15){vec3 l=lo;float r=fract(l.z*1.02);float web=smoothstep(.0,.08,r)*smoothstep(1.,.92,r);float wv=sin(l.z*90.)*sin((l.x+l.y)*90.);float cl=1.-smoothstep(60.,170.,dist);
  c*=(.86+.30*noise(l.yz*1.7+l.x))*(1.+.2*wv*cl);h=wv*.003*cl+web*.05*cl;ro=.88;}
 else if(m==16){vec3 l=lo;float p=noise(l.yz*9.+l.x*3.);c*=.93+.14*p;ro=.50+.12*p;h=p*.012*(1.-smoothstep(40.,120.,dist));trans=.10;}
 else if(m==17){ro=.10;}
 else if(m==10){float wv=noise(uv.xy*3.);c*=.72+.3*wv;ro=.85;}
 else if(m==11){float sc=noise(uv.xy*vec2(1.,9.)+lo.yz*3.);ro=.30+.22*sc;me=.88;c*=.85+.35*sc;}
 else if(m==12){float g=noise(uv.xy*2.+lo.yz*2.3+lo.x);ro=.58+.2*g;c*=.78+.4*g;}
 else if(m==13){ro=.07;me=.55;}
 if(h!=0.&&dist<2400.)n=bump(n,h);
 if(m==20||m==31||ly>=0){vec2 g=B.rg*2.-1.;g*=1.15;n=normalize(Tn*g.x+Bn*g.y+n*sqrt(max(.05,1.-dot(g,g))));ro=B.b;cav*=B.a;}
 ro=clamp(ro,.06,1.);
 vec3 L=SUN;float ndl=dot(n,L),lit=0.;
 if(ndl>0.||trans>0.){
  if(all(greaterThan(sn,vec3(.01)))&&all(lessThan(sn,vec3(.99)))){
   float a=hash(gl_FragCoord.xy)*6.28;mat2 rt=mat2(cos(a),-sin(a),sin(a),cos(a));

   #define TAPS(M) for(int i=0;i<M;i++){float r=sqrt((float(i)+.5)/float(M)),th=float(i)*2.4;lit+=texture(mapN,vec3(sn.xy+rt*vec2(cos(th),sin(th))*r*.0011,sn.z-.0007));}lit/=float(M);
   if(hq>.5){TAPS(8)}else{TAPS(4)}}
  else if(all(greaterThan(sf,vec3(0.)))&&all(lessThan(sf,vec3(1.)))){
   if(hq<.5)lit=texture(map,vec3(sf.xy,sf.z-.0011));
   else{for(int i=0;i<9;i++)lit+=texture(map,vec3(sf.xy+vec2(i%3-1,i/3-1)*.00026,sf.z-.0011));lit/=9.;}}
  else lit=1.;}
 float up=n.z*.5+.5;vec3 amb=mix(vec3(.36,.36,.38),vec3(.30,.42,.62),up)*(.82+.25*up);float open=1.;if(m==30)amb*=.7;
 if(desert>.5){vec3 g=(w+n0*42.-vlo)/(vhi-vlo);vec2 v=vec2(1.);
  if(volOn>.5&&plain<.5){vec3 k=smoothstep(vec3(0.),vec3(.03),g)*smoothstep(vec3(1.),vec3(.97),g);v=mix(v,texture(vol,g).rg,k.x*k.y*smoothstep(1.,.97,g.z));}
  else if(plain>.5)v=vec2(fl.w);
  open=v.r;v.r=v.r*v.r*.4+v.r*.6;amb=mix(vec3(.30,.30,.33),vec3(.34,.45,.64),up)*v.r*1.05+vec3(.62,.44,.27)*v.g*(.62-.42*n.z)*.62+vec3(.030,.026,.022);}
 vec3 lamp=vec3(0.);for(int i=0;i<8;i++){if(lp[i].w<=0.)continue;vec3 e=lp[i].xyz-w;float d=length(e);float f=clamp(1.-pow(d/lp[i].w,4.),0.,1.);
  lamp+=lc[i]*f*f/(d*d/3600.+.6)*max(dot(n,e/d)*.85+.15,0.);}
 vec3 H=normalize(V+L);float ndh=max(dot(n,H),0.),ndv=max(dot(n,V),.02),vdh=max(dot(V,H),0.),dl=max(ndl,0.);
 vec3 f0=mix(vec3(.04),c,me),dif=c*(1.-me);
 float a2=ro*ro*ro*ro,D=a2/(3.1416*pow(ndh*ndh*(a2-1.)+1.,2.)+1e-5),k=(ro+1.)*(ro+1.)/8.;
 float G=1./((dl*(1.-k)+k)*(ndv*(1.-k)+k)*4.);vec3 Fr=f0+(1.-f0)*pow(1.-vdh,5.);
 vec3 col=(dif+min(D*G,30.)*Fr)*SUNC*dl*lit;
 col+=dif*SUNC*trans*max(-ndl,0.)*.55*lit;
 vec3 r=reflect(-V,n);vec3 env=mix(mix(vec3(.62,.64,.68),air(vec3(r.xy,abs(r.z)+.02)),smoothstep(-.25,.15,r.z)),amb*1.3,ro*ro);
 if(desert>.5)env=mix(env*mix(.12,1.,open)*(plain>.5?.42:1.),amb*1.2,ro*ro*.8);
 vec3 Fe=f0+(max(vec3(1.-ro),f0)-f0)*pow(1.-ndv,5.);
 col+=(dif*amb+env*Fe*(1.-.45*ro))*cav+dif*lamp*cav;
 if(lo.z>.5&&uv.z>-.5&&own>.5&&plain<.5&&(m<10||m>=20)){vec3 k=texture(lmap,lo.xy).rgb;             // light baked into the map file
  col=dif*pow(k,vec3(1.7))*4.2*cav+dif*lamp*cav+(m>=50?0.:.10)*env*Fe*dot(k,vec3(.33));}
 if(m==4)col=pow(C,vec3(2.2))*(3.2+.7*sin(t*4.+w.z*.01));
 if(plain<.5){vec3 vd=-V;
  if(desert<.5&&sea<.5&&own<.5)col=mix(col,vec3(.74,.77,.82),smoothstep(620.,40.,w.z-floorZ)*.97);
  if(own<.5)col=mix(col,air(normalize(vec3(vd.xy,max(.02,vd.z)))),1.-exp(-pow(dist*(desert>.5?.000047:sea>.5?.000029:.0000385),desert>.5?1.1:1.35)));}
 o=vec4(col,plain>.5?0.:1.);}'''
DEPTH_F = '''#version 300 es
precision mediump float;void main(){}'''
COPY_F = '''#version 300 es
precision highp float;in vec2 q;out vec4 o;uniform sampler2D a;void main(){o=vec4(texture(a,q*.5+.5).rgb,0.);}'''
AO_F = '''#version 300 es
precision highp float;precision highp sampler2D;in vec2 q;out vec4 o;uniform sampler2D dp;uniform vec2 tn;
const float N=6.,F=60000.;
vec3 P(vec2 u){float d=texture(dp,u).r*2.-1.;float z=2.*N*F/(F+N-d*(F-N));return vec3((u*2.-1.)*tn*z,z);}
void main(){vec2 u=q*.5+.5;vec3 p=P(u);if(p.z>5000.){o=vec4(1.);return;}
 vec3 n=normalize(cross(dFdy(p),dFdx(p)));float rad=clamp(34./p.z/tn.y*.5,.004,.12),s=0.;
 float a=fract(52.9829*fract(dot(gl_FragCoord.xy,vec2(.06711,.00584))))*6.28;
 for(int i=0;i<12;i++){float r=(float(i)+.5)/12.;a+=2.39996;
  vec3 v=P(u+vec2(cos(a)*tn.y/tn.x,sin(a))*rad*r)-p;float l=length(v)+.01;
  s+=max(0.,dot(n,v)/l-.08)*smoothstep(90.,10.,l);}
 o=vec4(clamp(1.-s/12.*2.4,0.,1.));o=mix(o,vec4(1.),smoothstep(2500.,5000.,p.z));}'''
BRIGHT_F = '''#version 300 es
precision highp float;in vec2 q;out vec4 o;uniform sampler2D a;uniform vec2 sun;uniform float on;
void main(){vec2 u=q*.5+.5;vec4 c=texture(a,u);vec3 b=min(max(c.rgb-1.25,0.),6.);float s=0.;
 if(on>0.){vec2 d=(sun-u)/22.;vec2 p=u;for(int i=0;i<22;i++){p+=d;if(all(greaterThan(p,vec2(0.)))&&all(lessThan(p,vec2(1.))))
  s+=(1.-texture(a,p).a)*(1.-float(i)/22.);}s=s/11.*on*exp(-length((sun-u)*vec2(1.6,1.))*2.2);}
 o=vec4(b,s);}'''
BLUR_F = '''#version 300 es
precision highp float;in vec2 q;out vec4 o;uniform sampler2D a;uniform vec2 d;
void main(){vec2 u=q*.5+.5;o=texture(a,u)*.227;
 o+=(texture(a,u+d*1.385)+texture(a,u-d*1.385))*.316;o+=(texture(a,u+d*3.231)+texture(a,u-d*3.231))*.0703;}'''
POST_F = '''#version 300 es
precision highp float;in vec2 q;out vec4 o;uniform sampler2D a,b1,b2,ao;uniform float t,aoOn,ex;uniform vec2 px;
void main(){vec2 u=q*.5+.5;vec4 c=texture(a,u);vec3 v=c.rgb;
 if(aoOn>.5){float k=0.;for(int i=0;i<4;i++)k+=texture(ao,u+(vec2(i%2,i/2)*2.-1.)*px).r;v*=mix(1.,k*.25,c.a*.85);}
 vec4 g=texture(b1,u),g2=texture(b2,u);v+=g.rgb*.10+g2.rgb*.16+vec3(1.,.78,.52)*(g.a+g2.a)*.16;
 v*=ex*(1.-.26*dot(q,q)*.5);
 v=clamp(v*(2.51*v+.03)/(v*(2.43*v+.59)+.14),0.,1.);v=pow(v,vec3(1./2.2));
 float l=dot(v,vec3(.3,.6,.1));v=mix(vec3(l),v,.96);
 v+=(fract(sin(dot(gl_FragCoord.xy+fract(t)*61.,vec2(12.9898,78.233)))*43758.5453)-.5)*.014;o=vec4(v,1.);}'''


def cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def norm(a):
    k = sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2) or 1.0
    return a[0] / k, a[1] / k, a[2] / k


def mul(a, b):
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def view(eye, F, R, U):
    d = lambda v: -(v[0] * eye[0] + v[1] * eye[1] + v[2] * eye[2])
    return [R[0], U[0], -F[0], 0, R[1], U[1], -F[1], 0, R[2], U[2], -F[2], 0, d(R), d(U), -d(F), 1]


def persp(tx, ty, n, f):
    return [1 / tx, 0, 0, 0, 0, 1 / ty, 0, 0, 0, 0, (f + n) / (n - f), -1, 0, 0, 2 * f * n / (n - f), 0]


class Mesh:
    """Builds the static vertex list for a world: pos3 normal3 colour3 uv+material3."""

    def __init__(self):
        self.v = array('f')

    def poly(self, pts, n, c, mat=PAINT, uvs=None):
        for i in range(1, len(pts) - 1):
            for k in (0, i, i + 1):
                u = uvs[k] if uvs else (0, 0)
                self.v.extend((*pts[k], *n, *c, u[0], u[1], mat))

    def brush(self, b):
        for n, _, pts in b.draw:
            sail = b.uv and abs(n[2]) > .1 and n[2] > 0
            uvs = [b.uv.get(p, (0, 0)) for p in pts] if sail else None
            c = b.color if not b.uv or sail else tuple(k * .62 for k in b.color)
            self.poly(pts, n, STEEL if b.uv and not sail else c, b.mat if not b.uv or sail else PAINT, uvs)

    def tube(self, a, b, r0, r1, c, mat=PAINT, sides=6):
        d = norm([b[i] - a[i] for i in range(3)])
        s = norm(cross(d, (0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0)))
        t = cross(d, s)
        ring = [tuple(s[i] * cos(k * 2 * pi / sides) + t[i] * sin(k * 2 * pi / sides) for i in range(3))
                for k in range(sides + 1)]
        for k in range(sides):
            p, q = ring[k], ring[k + 1]
            m = norm([p[i] + q[i] for i in range(3)])
            self.poly([[a[i] + p[i] * r0 for i in range(3)], [a[i] + q[i] * r0 for i in range(3)],
                       [b[i] + q[i] * r1 for i in range(3)], [b[i] + p[i] * r1 for i in range(3)]], m, c, mat)

    def ball(self, x, y, z, r, c1, c2):
        """Tapered balloon with twelve coloured gores, a skirt band and a basket collar."""
        prof = [(-1.18, .16), (-1.08, .27), (-.9, .47), (-.7, .67), (-.48, .84), (-.24, .955), (0, 1.0), (.24, .97), (.48, .87), (.68, .71), (.84, .5), (.94, .26), (.97, 0)]
        G = 36
        for j in range(len(prof) - 1):
            (h0, w0), (h1, w1) = prof[j], prof[j + 1]
            for g in range(G):
                a0, a1 = g * 2 * pi / G, (g + 1) * 2 * pi / G
                P = lambda a, w, h: (x + cos(a) * w * r, y + sin(a) * w * r, z + h * r)
                pts = [P(a0, w0, h0), P(a1, w0, h0), P(a1, w1, h1), P(a0, w1, h1)]
                c = MUSTARD if j == 5 else (c1 if (g // 3) % 2 else c2)
                if w1 == 0:
                    pts = pts[:3]
                # smooth normals, puffed out between the seams
                sl = [(prof[min(len(prof) - 1, e + 1)][0] - prof[max(0, e - 1)][0], prof[max(0, e - 1)][1] - prof[min(len(prof) - 1, e + 1)][1]) for e in (j, j + 1)]
                ns = []
                for a, e in ((a0, 0), (a1, 0), (a1, 1), (a0, 1)):
                    puff = ((g + (a == a1)) % 3 - 1.5) * .16
                    ns.append(norm((cos(a + puff) * sl[e][0], sin(a + puff) * sl[e][0], sl[e][1])))
                for i in range(1, len(pts) - 1):
                    for e in (0, i, i + 1):
                        self.v.extend((*pts[e], *ns[e], *c, 0, 0, CLOTH))

    def rock(self, x, y, top, r, depth):
        rnd = random.Random(int(x * 7 + y * 3 + r))
        S, J = 30, 8
        lump = [rnd.uniform(.84, 1.0) for _ in range(S)]
        grid = []
        for j in range(J + 1):
            k = j / J
            row = []
            for i in range(S):
                a = i * 2 * pi / S + (rnd.uniform(-.06, .06) if j else 0)
                w = r * (1 - k ** 1.5 * .9) * ((.6 + .4 * lump[i]) * rnd.uniform(.88, 1.1) if j else .985)
                if j == J:
                    w *= .3
                row.append((x + cos(a) * w, y + sin(a) * w, top - depth * k * (rnd.uniform(.88, 1.22) if j else 1)))
            grid.append(row)
        for j in range(J):
            for i in range(S):
                p, q, s, t = grid[j][i], grid[j][(i + 1) % S], grid[j + 1][(i + 1) % S], grid[j + 1][i]
                for tri in ((p, t, s), (p, s, q)):
                    n = norm(cross([tri[1][c] - tri[0][c] for c in range(3)], [tri[2][c] - tri[0][c] for c in range(3)]))
                    self.poly(tri, n, GRANITE, ROCK)

    def ring(self, c, d, r, col):
        s, u = (d[1], -d[0], 0), (0, 0, 1)
        N = 28
        P = lambda a, k, o: [c[i] + (s[i] * cos(a) + u[i] * sin(a)) * k + d[i] * o for i in range(3)]
        for k in range(N):
            a, b = k * 2 * pi / N, (k + 1) * 2 * pi / N
            cc = col if k % 4 < 2 else CREAM
            m = (a + b) / 2
            out = tuple(s[i] * cos(m) + u[i] * sin(m) for i in range(3))
            self.poly([P(a, r + 16, -14), P(a, r + 16, 14), P(b, r + 16, 14), P(b, r + 16, -14)], out, cc)
            self.poly([P(a, r, 14), P(a, r, -14), P(b, r, -14), P(b, r, 14)], tuple(-q for q in out), cc)
            for o in (-14, 14):
                e = [P(a, r, o), P(b, r, o), P(b, r + 16, o), P(a, r + 16, o)]
                self.poly(e if o < 0 else e[::-1], tuple(q * (1 if o > 0 else -1) for q in d), cc)

    def pad(self, x, y, z, r, v):
        up = (0, 0, 1)
        for r0, r1, col, mat in ((r, r - 12, CREAM, GLOW), (r - 14, 0, MUSTARD, GLOW)):
            for k in range(20):
                a, b = k * pi / 10, (k + 1) * pi / 10
                h = z + 2.5
                self.poly([(x + cos(a) * r0, y + sin(a) * r0, h), (x + cos(b) * r0, y + sin(b) * r0, h),
                           (x + cos(b) * r1, y + sin(b) * r1, h), (x + cos(a) * r1, y + sin(a) * r1, h)], up, col, mat)
        k = sqrt(v[0] ** 2 + v[1] ** 2) or 1
        dx, dy = v[0] / k, v[1] / k
        for o in (-22, 6):
            T = lambda f, s: (x + dx * (f + o) - dy * s, y + dy * (f + o) + dx * s, z + 4)
            self.poly([T(-6, 30), T(-6, 16), T(12, 0), T(26, 0)], up, (.75, .2, .15), GLOW)
            self.poly([T(26, 0), T(12, 0), T(-6, -16), T(-6, -30)], up, (.75, .2, .15), GLOW)

    def kite(self, x, y, z, s, a, c):
        r = (cos(a), sin(a))
        P = lambda u, v, o=0: (x + r[0] * u * s - r[1] * o, y + r[1] * u * s + r[0] * o, z + v * s + o * .4)
        n = norm((-r[1], r[0], .35))
        for q, k in (([P(0, 1), P(-.7, .2), P(0, 0)], c), ([P(0, 1), P(0, 0), P(.7, .2)], CREAM),
                     ([P(-.7, .2), P(0, -1.3), P(0, 0)], CREAM), ([P(0, 0), P(0, -1.3), P(.7, .2)], c)):
            self.poly(q, n, k, CLOTH)
            self.poly(q[::-1], tuple(-i for i in n), k, CLOTH)
        last = P(0, -1.3)
        for i in range(1, 9):
            p = P(sin(i * .9) * .22, -1.3 - i * .4)
            self.tube(last, p, 3, 3, CREAM, CLOTH, 3)
            if i % 2 == 0:
                self.poly([(p[0] - r[0] * 16, p[1] - r[1] * 16, p[2] + 9), (p[0] - r[0] * 16, p[1] - r[1] * 16, p[2] - 9),
                           (p[0] + r[0] * 16, p[1] + r[1] * 16, p[2] + 9), (p[0] + r[0] * 16, p[1] + r[1] * 16, p[2] - 9)], n, c, CLOTH)
            last = p


def build(world):
    m = Mesh()
    m.v.extend(getattr(world, 'verts', ()))
    for b in world.brushes:
        m.brush(b)
    for t in world.tubes:
        m.tube(*t)
    for b in world.balls:
        m.ball(*b)
    for c, d, r, col in world.rings:
        m.ring(c, d, r, col)
    for c, d, r, *_ in world.gates:
        m.ring(c, d, r, TEAL_GLOW)
        for a in range(0, 12):
            k, h = a * pi / 6, r * .72
            p = (c[0] + d[1] * cos(k) * h, c[1] - d[0] * cos(k) * h, c[2] + sin(k) * h)
            m.tube(p, [p[i] + d[i] * 60 for i in range(3)], 5, 1, TEAL_GLOW, GLOW, 4)
    for p in world.pads:
        m.pad(*p)
    for k in world.kites:
        m.kite(*k)
    for r in world.rocks:
        m.rock(*r)
    return m.v


TEAL_GLOW = (.25, .85, .80)


def _smooth_ball():
    v = array('f')
    A, B = 14, 9
    P = lambda i, j: (sin(pi * j / B) * cos(2 * pi * i / A), sin(pi * j / B) * sin(2 * pi * i / A), cos(pi * j / B))
    for j in range(B):
        for i in range(A):
            a, b, c, d = P(i, j), P(i, j + 1), P(i + 1, j + 1), P(i + 1, j)
            for t in ((a, b, c), (a, c, d)):
                for p in t:
                    v.extend((p[0] / 2, p[1] / 2, p[2] / 2, *p))
    return v


def _cylinder():
    v = array('f')
    N = 14
    for i in range(N):
        a, b = 2 * pi * i / N, 2 * pi * (i + 1) / N
        p, q = (cos(a), sin(a)), (cos(b), sin(b))
        E = lambda x, r, k=1: (x, r[0] / 2 * k, r[1] / 2 * k)
        for x, r in ((-.5, p), (.5, p), (.5, q), (-.5, p), (.5, q), (-.5, q)):
            v.extend((*E(x, r), 0, *r))
        for x in (-.5, .5):
            for pt in (E(x, p, 0), E(x, p), E(x, q)):
                v.extend((*pt, 2 * x, 0, 0))
    return v


def _soft_box():
    k = .43
    cube = Brush([tuple(s[i] * (.5 if i == a else k) for i in range(3)) for a in range(3)
                  for s in ((x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1))])
    v = array('f')
    for n, _, pts in cube.faces:
        for i in range(1, len(pts) - 1):
            for j in (0, i, i + 1):
                q = pts[j]
                v.extend((*q, *norm([n[c] * .85 + q[c] * .3 for c in range(3)])))
    return v


def _gun(pieces, shapes):
    """All pieces of a weapon as one mesh: place, normal, colour and surface, and where on its piece each point lies."""
    out = array('f')
    for kind, c, s, col, m in pieces:
        v = shapes[kind]
        for i in range(0, len(v), 6):
            x, y, z, a, b, d = v[i:i + 6]
            out.extend((x * s[0] + c[0], y * s[1] + c[1], z * s[2] + c[2], *norm((a / s[0], b / s[1], d / s[2])), *col, m, x, y))
    return out


class Renderer:
    MAXI = 1400
    KINDS = ('box', 'ball', 'cyl', *GUNS)

    def __init__(self, canvas):
        self.cv = canvas
        gl = self.gl = canvas.getContext('webgl2', _obj(antialias=False, alpha=False, powerPreference='high-performance'))
        if not gl:
            raise RuntimeError('NO-3D')
        info = gl.getExtension('WEBGL_debug_renderer_info')
        self.card = str(gl.getParameter(info.UNMASKED_RENDERER_WEBGL if info else gl.RENDERER) or '')
        self.software = any(k in self.card.lower() for k in ('swiftshader', 'basic render', 'llvmpipe', 'software'))
        self.hdr = bool(gl.getExtension('EXT_color_buffer_float') or gl.getExtension('EXT_color_buffer_half_float'))
        gl.getExtension('OES_texture_float_linear')
        self.lines, self.scale, self.quality, self.size = 1080, 1.0, 2, None
        self.plain = False
        self.shade, self.vbox, self.desert = 1.0, None, 0.0
        self.puffs, self.lights, self.ex, self.squad, self.mine = array('f'), [], .8, [], None
        self.clear()
        self.own = self._bins()
        P = self._prog
        self.sky = P(TRI_V, SKY_F, 'eye F R U t floorZ hq nz desert sea')
        names = 'VP SH SN eye t floorZ plain map mapN nz desert ta tb vol vlo vhi volOn hq lp lc fl sea pics lmap own'
        self.prog, self.iprog = P(WORLD_V, WORLD_F, names), P(INST_V, WORLD_F, names)
        self.sprog = P(SKIN_V, WORLD_F, names + ' J tint')
        self.depth, self.idepth, self.sdepth = P(WORLD_V, DEPTH_F, 'VP t'), P(INST_V, DEPTH_F, 'VP'), P(SKIN_V, DEPTH_F, 'VP J')
        self.dust = P(DUST_V, PUFF_F, 'VP R U dp eye px t hq nz clock')
        self.puff, self.volp = P(PUFF_V, PUFF_F, 'VP R U dp eye px t hq nz'), P(TRI_V, VOL_F, 'map M lo hi dir z sun')
        self.copy, self.aop = P(TRI_V, COPY_F, 'a'), P(TRI_V, AO_F, 'dp tn')
        self.bright, self.blur = P(TRI_V, BRIGHT_F, 'a sun on'), P(TRI_V, BLUR_F, 'a d')
        self.post = P(TRI_V, POST_F, 'a b1 b2 ao t aoOn px ex')
        self.empty = gl.createVertexArray()
        self.vaos = {}
        tube = _cylinder()
        self.shapes = dict(box=_soft_box(), ball=_smooth_ball(), cyl=tube, can=array('f', [v for i in range(0, len(tube), 3) for v in (tube[i + 2], tube[i + 1], -tube[i])]))
        for kind in self.KINDS[:3]:
            self._shape(kind)
        self.ijs = Float32Array.new(self.MAXI * 16)
        # tiling noise
        self.noise = gl.createTexture()
        gl.bindTexture(gl.TEXTURE_2D, self.noise)
        px = Uint8Array.new(65536)
        px.assign(random.Random(5).randbytes(65536))
        gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, 256, 256, 0, gl.RED, gl.UNSIGNED_BYTE, px)
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
        self._bake()
        self._soldiers()
        self.pvao, self.pbuf = gl.createVertexArray(), gl.createBuffer()
        gl.bindVertexArray(self.pvao)
        gl.bindBuffer(gl.ARRAY_BUFFER, self.pbuf)
        gl.bufferData(gl.ARRAY_BUFFER, 300 * 32, gl.DYNAMIC_DRAW)
        self._pairs()
        r = random.Random(9).uniform                       # dust hanging over the streets; the graphics card moves it
        self.dvao, self.dn = gl.createVertexArray(), 34
        gl.bindVertexArray(self.dvao)
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
        gl.bufferData(gl.ARRAY_BUFFER, self._f32([v for _ in range(self.dn) for v in (r(-900, 900), r(-900, 900), r(10, 120), r(50, 150), r(.03, .10), 0, 0, 0)]), gl.STATIC_DRAW)
        self._pairs()
        self.SN, self.due, self.clock = None, True, 0.0
        self.vol = self._volume()
        self.pics, self.lmap = gl.createTexture(), gl.createTexture()          # filled by map files
        for kind, tex in ((gl.TEXTURE_2D_ARRAY, self.pics), (gl.TEXTURE_2D, self.lmap)):
            gl.activeTexture(gl.TEXTURE0)
            gl.bindTexture(kind, tex)
            gl.texParameteri(kind, gl.TEXTURE_MIN_FILTER, gl.NEAREST)
        self._sheets(None)
        self.near_n = 2048
        self.near_tex, self.near_fb = self._shadow(self.near_n)
        self.far_tex = self.far_fb = self.wvao = None

    def _shape(self, kind):
        """The mesh of a basic shape or a weapon, made the first time it is seen."""
        gl, gun, shapes = self.gl, kind in GUNS, self.shapes
        v = _gun(GUNS[kind], shapes) if gun else shapes[kind]
        most, size = (64, 12) if gun else (self.MAXI, 6)
        vao = gl.createVertexArray()
        gl.bindVertexArray(vao)
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
        gl.bufferData(gl.ARRAY_BUFFER, self._f32(v), gl.STATIC_DRAW)
        for loc, n, off in ((0, 3, 0), (1, 3, 12), (8, 4, 24), (9, 2, 40)) if gun else ((0, 3, 0), (1, 3, 12), (9, 2, 0)):
            gl.enableVertexAttribArray(loc)
            gl.vertexAttribPointer(loc, n, gl.FLOAT, False, size * 4, off)
        buf = gl.createBuffer()
        gl.bindBuffer(gl.ARRAY_BUFFER, buf)
        gl.bufferData(gl.ARRAY_BUFFER, most * 64, gl.DYNAMIC_DRAW)
        for loc in range(4, 8 if gun else 9):
            gl.enableVertexAttribArray(loc)
            gl.vertexAttribPointer(loc, 4 if loc == 8 else 3, gl.FLOAT, False, 64, (loc - 4) * 12)
            gl.vertexAttribDivisor(loc, 1)
        self.vaos[kind] = (vao, buf, len(v) // size, most)
        return self.vaos[kind]

    def warm(self):
        """Prepare one more weapon while nothing else is going on."""
        k = next((k for k in GUNS if k not in self.vaos), None)
        if k:
            self._shape(k)

    def _pairs(self):
        gl = self.gl
        for loc in (0, 1):
            gl.enableVertexAttribArray(loc)
            gl.vertexAttribPointer(loc, 4, gl.FLOAT, False, 32, loc * 16)
            gl.vertexAttribDivisor(loc, 1)

    def _bake(self):
        """Paint every material tile once, with mipmaps and anisotropic filtering."""
        gl, n = self.gl, 1024
        an = gl.getExtension('EXT_texture_filter_anisotropic')
        prog, u = self._prog(surfaces.V, surfaces.GEN, 'nz L normal ta slope')
        k = len(surfaces.LAYERS)
        gl.useProgram(prog)
        gl.disable(gl.DEPTH_TEST)
        gl.bindVertexArray(self.empty)
        gl.viewport(0, 0, n, n)
        gl.uniform1i(u['nz'], 0)
        gl.uniform1i(u['ta'], 1)
        fb = gl.createFramebuffer()
        self.tiles = []
        for stage, fmt in enumerate((gl.SRGB8_ALPHA8, gl.RGBA8)):
            t = gl.createTexture()
            gl.activeTexture(gl.TEXTURE1 + stage)
            gl.bindTexture(gl.TEXTURE_2D_ARRAY, t)
            gl.texStorage3D(gl.TEXTURE_2D_ARRAY, 11, fmt, n, n, k)
            for a, b in ((gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR), (gl.TEXTURE_MAG_FILTER, gl.LINEAR),
                         (gl.TEXTURE_WRAP_S, gl.REPEAT), (gl.TEXTURE_WRAP_T, gl.REPEAT)):
                gl.texParameteri(gl.TEXTURE_2D_ARRAY, a, b)
            if an:
                gl.texParameterf(gl.TEXTURE_2D_ARRAY, an.TEXTURE_MAX_ANISOTROPY_EXT, min(8, gl.getParameter(an.MAX_TEXTURE_MAX_ANISOTROPY_EXT)))
            if not stage:                                    # never sample a texture while painting it
                gl.bindTexture(gl.TEXTURE_2D_ARRAY, None)
            gl.activeTexture(gl.TEXTURE0)
            gl.bindTexture(gl.TEXTURE_2D, self.noise)
            gl.bindFramebuffer(gl.FRAMEBUFFER, fb)
            gl.uniform1i(u['normal'], stage)
            for i in range(k):
                gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, t, 0, i)
                gl.uniform1i(u['L'], i)
                gl.uniform1f(u['slope'], surfaces.DEPTH[i] / (2 * surfaces.SIZE[i] / n))
                gl.drawArrays(gl.TRIANGLES, 0, 3)
            gl.activeTexture(gl.TEXTURE1 + stage)
            gl.bindTexture(gl.TEXTURE_2D_ARRAY, t)
            gl.generateMipmap(gl.TEXTURE_2D_ARRAY)
            self.tiles.append(t)
        gl.activeTexture(gl.TEXTURE0)
        gl.deleteFramebuffer(fb)

    def _soldiers(self):
        gl = self.gl
        self.kit = []
        for team in (0, 1):
            m, arms = soldier.build(team)
            vao = gl.createVertexArray()
            gl.bindVertexArray(vao)
            gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer())
            gl.bufferData(gl.ARRAY_BUFFER, self._f32(m.v), gl.STATIC_DRAW)
            for loc, n, off in ((0, 3, 0), (1, 3, 12), (2, 3, 24), (3, 4, 36)):
                gl.enableVertexAttribArray(loc)
                gl.vertexAttribPointer(loc, n, gl.FLOAT, False, 52, off)
            gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer())
            ix = Uint16Array.new(len(m.i))
            ix.assign(m.i)
            gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, ix, gl.STATIC_DRAW)
            gl.bindVertexArray(None)
            self.kit.append((vao, len(m.i), arms))
        self.bones = Float32Array.new(192)

    def _volume(self):
        gl = self.gl
        t = gl.createTexture()
        gl.activeTexture(gl.TEXTURE0)
        gl.bindTexture(gl.TEXTURE_3D, t)
        gl.texStorage3D(gl.TEXTURE_3D, 1, gl.RGBA16F if self.hdr else gl.RGBA8, 128, 96, 16)
        for a in (gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER):
            gl.texParameteri(gl.TEXTURE_3D, a, gl.LINEAR)
        for a in (gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R):
            gl.texParameteri(gl.TEXTURE_3D, a, gl.CLAMP_TO_EDGE)
        return t

    def _daylight(self, lo, hi):
        """How much sky and how much sun reaches every point of a town: 48 shadow maps, one per
        patch of sky, added up into a 3D texture. Gives soft shade indoors and warm bounce outside."""
        gl = self.gl
        tex, fb = self._shadow(1024)
        out = gl.createFramebuffer()
        p, u = self.volp
        cx, cy, cz = ((lo[i] + hi[i]) / 2 for i in range(3))
        rad = sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3))) / 2
        n, total, dirs = 48, 0.0, []
        for i in range(n):
            z = 1 - (i + .5) / n * .97
            a, r = i * 2.399963, sqrt(1 - z * z)
            dirs.append((cos(a) * r, sin(a) * r, z))
            total += z

        def slices(shadow, M, d, sun):
            gl.bindFramebuffer(gl.FRAMEBUFFER, out)
            gl.viewport(0, 0, 128, 96)
            gl.disable(gl.DEPTH_TEST)
            gl.enable(gl.BLEND)
            gl.blendFunc(gl.ONE, gl.ONE)
            gl.useProgram(p)
            gl.activeTexture(gl.TEXTURE0)
            gl.bindTexture(gl.TEXTURE_2D, shadow)
            gl.uniform1i(u['map'], 0)
            gl.uniformMatrix4fv(u['M'], False, M)
            gl.uniform3f(u['lo'], *lo)
            gl.uniform3f(u['hi'], *hi)
            gl.uniform3f(u['dir'], *d)
            gl.uniform1f(u['sun'], sun)
            gl.bindVertexArray(self.empty)
            for k in range(16):
                gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, self.vol, 0, k)
                gl.uniform1f(u['z'], (k + .5) / 16)
                gl.drawArrays(gl.TRIANGLES, 0, 3)
            gl.disable(gl.BLEND)
        gl.bindFramebuffer(gl.FRAMEBUFFER, out)
        gl.clearColor(0, 0, 0, 0)
        for k in range(16):
            gl.framebufferTextureLayer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, self.vol, 0, k)
            gl.clear(gl.COLOR_BUFFER_BIT)
        for d in dirs:
            F = tuple(-c for c in d)
            R = norm(cross(F, (0, 0, 1)))
            V = view((cx, cy, cz), F, R, cross(R, F))
            M = self._f32(mul(_ortho([-rad, -rad, -rad], [rad, rad, rad]), V))
            self._cast(fb, 1024, M)
            slices(tex, M, d, -1 / total)
        slices(self.far_tex, self.SH, (0, 0, 1), 1.0)
        gl.deleteFramebuffer(fb)
        gl.deleteFramebuffer(out)
        gl.deleteTexture(tex)

    def _cast(self, fb, n, M, t=0.0, box=None):
        """Draw the level into a shadow map; `box` limits it to nearby pieces."""
        gl = self.gl
        gl.bindFramebuffer(gl.FRAMEBUFFER, fb)
        gl.viewport(0, 0, n, n)
        gl.enable(gl.DEPTH_TEST)
        gl.depthMask(True)
        gl.clear(gl.DEPTH_BUFFER_BIT)
        gl.useProgram(self.depth[0])
        gl.uniformMatrix4fv(self.depth[1]['VP'], False, M)
        gl.uniform1f(self.depth[1]['t'], t)
        gl.bindVertexArray(self.wvao)
        if box:
            x, y, k = box
            a = b = 0                                         # neighbours are joined into one call
            for s, e in [q[:2] for q in self.parts if -k - q[5] < q[2] - x < k + q[5] and -k - q[5] < q[3] - y < k + q[5]]:
                if s != b:
                    if b > a:
                        gl.drawArrays(gl.TRIANGLES, a, b - a)
                    a = s
                b = e
            if b > a:
                gl.drawArrays(gl.TRIANGLES, a, b - a)
        else:
            gl.drawArrays(gl.TRIANGLES, 0, self.wn)

    def _bins(self):
        return {k: array('f') for k in self.KINDS}

    def clear(self):
        self.inst = self._bins()

    def _f32(self, a):
        j = Float32Array.new(len(a))
        j.assign(a if isinstance(a, array) else array('f', a))
        return j

    def _prog(self, vs, fs, names):
        gl = self.gl
        p = gl.createProgram()
        for kind, src in ((gl.VERTEX_SHADER, vs), (gl.FRAGMENT_SHADER, fs)):
            s = gl.createShader(kind)
            gl.shaderSource(s, src)
            gl.compileShader(s)
            if not gl.getShaderParameter(s, gl.COMPILE_STATUS):
                raise RuntimeError('SHADER ' + str(gl.getShaderInfoLog(s)))
            gl.attachShader(p, s)
        gl.linkProgram(p)
        if not gl.getProgramParameter(p, gl.LINK_STATUS):
            raise RuntimeError('SHADER ' + str(gl.getProgramInfoLog(p)))
        return p, {n: gl.getUniformLocation(p, n) for n in names.split()}

    def _tex(self, w, h, kind='color'):
        gl = self.gl
        t = gl.createTexture()
        gl.bindTexture(gl.TEXTURE_2D, t)
        if kind == 'color' and self.hdr:
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, None)
        elif kind == 'depth':
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.DEPTH_COMPONENT24, w, h, 0, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, None)
        else:
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, None)
        f = gl.NEAREST if kind == 'depth' else gl.LINEAR
        for a, b in ((gl.TEXTURE_MIN_FILTER, f), (gl.TEXTURE_MAG_FILTER, f),
                     (gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE), (gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)):
            gl.texParameteri(gl.TEXTURE_2D, a, b)
        return t

    def _fbo(self, color=None, depth=None):
        gl = self.gl
        fb = gl.createFramebuffer()
        gl.bindFramebuffer(gl.FRAMEBUFFER, fb)
        if color:
            gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, color, 0)
        if depth:
            gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, depth, 0)
        return fb

    def _shadow(self, n):
        gl = self.gl
        t = self._tex(n, n, 'depth')
        for a, b in ((gl.TEXTURE_MIN_FILTER, gl.LINEAR), (gl.TEXTURE_MAG_FILTER, gl.LINEAR),
                     (gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE)):
            gl.texParameteri(gl.TEXTURE_2D, a, b)
        return t, self._fbo(None, t)

    def _targets(self, w, h):
        """(Re)create every screen-sized buffer."""
        gl = self.gl
        if self.size:
            for t in self.texs:
                gl.deleteTexture(t)
            for f in self.fbs:
                gl.deleteFramebuffer(f)
            for r in self.rbs:
                gl.deleteRenderbuffer(r)
        self.size, self.texs, self.fbs, self.rbs = (w, h, self.quality), [], [], []
        hw, hh, qw, qh = max(1, w // 2), max(1, h // 2), max(1, w // 4), max(1, h // 4)
        self.half, self.quart, self.eighth = (hw, hh), (qw, qh), (max(1, w // 10), max(1, h // 10))
        T = self._tex
        self.t_col, self.t_dep = T(w, h), T(w, h, 'depth')
        self.t_sky, self.t_ao = T(hw, hh), T(hw, hh, 'plain')
        self.t_b = [T(qw, qh), T(qw, qh), T(*self.eighth), T(*self.eighth)]
        self.f_res = self._fbo(self.t_col, self.t_dep)
        self.f_sky, self.f_ao = self._fbo(self.t_sky), self._fbo(self.t_ao)
        self.f_b = [self._fbo(t) for t in self.t_b]
        n = 4 if self.quality and not self.plain else 0
        self.f_ms = gl.createFramebuffer()
        gl.bindFramebuffer(gl.FRAMEBUFFER, self.f_ms)
        self.rbs = []
        self.texs = [self.t_col, self.t_dep, self.t_sky, self.t_ao, *self.t_b]
        self.fbs = [self.f_res, self.f_sky, self.f_ao, *self.f_b, self.f_ms]
        for fmt, at in ((gl.RGBA16F if self.hdr else gl.RGBA8, gl.COLOR_ATTACHMENT0), (gl.DEPTH_COMPONENT24, gl.DEPTH_ATTACHMENT)):
            r = gl.createRenderbuffer()
            gl.bindRenderbuffer(gl.RENDERBUFFER, r)
            gl.renderbufferStorageMultisample(gl.RENDERBUFFER, n, fmt, w, h)
            gl.framebufferRenderbuffer(gl.FRAMEBUFFER, at, gl.RENDERBUFFER, r)
            self.rbs.append(r)
        if gl.checkFramebufferStatus(gl.FRAMEBUFFER) != gl.FRAMEBUFFER_COMPLETE:
            if self.plain and not self.hdr:
                raise RuntimeError('BUFFERS')
            # a weaker driver: first without edge smoothing, then with ordinary colours
            self.plain, self.hdr = True, self.hdr and not self.plain
            return self._targets(w, h)

    def load(self, world, verts):
        """Upload a world and bake its large shadow map once."""
        gl = self.gl
        self.world = world
        self._sheets(world)
        self.sea = 1.0 if hasattr(world, 'sea') else 0.0
        self.floor = world.sea if self.sea else world.kill_z - 250.0
        if self.wvao:
            gl.deleteBuffer(self.wbuf)
            gl.deleteVertexArray(self.wvao)
        self.wvao, self.wbuf = gl.createVertexArray(), gl.createBuffer()
        gl.bindVertexArray(self.wvao)
        gl.bindBuffer(gl.ARRAY_BUFFER, self.wbuf)
        gl.bufferData(gl.ARRAY_BUFFER, self._f32(verts), gl.STATIC_DRAW)
        for loc in range(4):
            gl.enableVertexAttribArray(loc)
            gl.vertexAttribPointer(loc, 3, gl.FLOAT, False, 48, loc * 12)
        self.wn, self.SN = len(verts) // 12, None
        self.parts, step = [], 3072
        for s in range(0, self.wn, step):
            e = min(self.wn, s + step)
            q = verts[s * 12:e * 12]
            lo, hi = zip(*((min(q[i::12]), max(q[i::12])) for i in range(3)))
            self.parts.append((s, e, *((a + b) / 2 for a, b in zip(lo, hi)), sqrt(sum((b - a) ** 2 for a, b in zip(lo, hi))) / 2 + 12))
        self.desert = 1.0 if getattr(world, 'desert', False) else 0.0
        F = tuple(-c for c in SUN)
        R = norm(cross(F, (0, 0, 1)))
        U = cross(R, F)
        self.light = (R, U, F)
        V = self.lview = view((0, 0, 0), F, R, U)
        lo, hi = [1e9] * 3, [-1e9] * 3
        bd = getattr(world, 'bounds', None)
        ext = getattr(world, 'extent', None)
        solids = [[(x, y, z) for x in (ext[0][0], ext[1][0]) for y in (ext[0][1], ext[1][1]) for z in (ext[0][2], ext[1][2])]] if ext else [[(x, y, z) for x in (bd[0][0], bd[1][0]) for y in (bd[0][1], bd[1][1]) for z in (bd[0][2], bd[1][2])]] if bd else [b.pts for b in world.brushes if b.solid]
        for pts in solids:
            if pts:
                for p in pts:
                    for r in range(3):
                        q = V[r] * p[0] + V[4 + r] * p[1] + V[8 + r] * p[2]
                        lo[r], hi[r] = min(lo[r], q), max(hi[r], q)
        for r in range(3):
            lo[r] -= (60 if bd else 700) if r < 2 else 100
            hi[r] += (60 if bd else 700) if r < 2 else 3500
        self.SH = self._f32(mul(_ortho(lo, hi), V))
        n = min(4096, gl.getParameter(gl.MAX_TEXTURE_SIZE))
        if not self.far_tex:
            self.far_tex, self.far_fb = self._shadow(n)
        gl.disable(gl.CULL_FACE)
        self._cast(self.far_fb, n, self.SH)
        self.vbox = bd
        if bd and self.hdr:
            self._daylight(*bd)
        gl.bindFramebuffer(gl.FRAMEBUFFER, None)

    def _sheets(self, world):
        """Pictures and baked light that came with a map file."""
        gl, self.sheet = self.gl, getattr(world, 'sheet', None)
        TA, T2, RGBA, U8 = gl.TEXTURE_2D_ARRAY, gl.TEXTURE_2D, gl.RGBA, gl.UNSIGNED_BYTE

        def give(b):
            a = Uint8Array.new(len(b))
            a.assign(b)
            return a
        gl.activeTexture(gl.TEXTURE0)
        gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
        pics = world.images if self.sheet else []
        W = H = 512
        gl.deleteTexture(self.pics)                        # the last map's pictures go, whatever comes next
        self.pics = gl.createTexture()
        gl.bindTexture(TA, self.pics)
        if not pics:                                       # a stand-in: every sampler needs a texture
            gl.texImage3D(TA, 0, RGBA, 1, 1, 1, 0, RGBA, U8, give(bytes([255] * 4)))
            gl.texParameteri(TA, gl.TEXTURE_MIN_FILTER, gl.NEAREST)
        else:
            if len(pics) < 17:
                W = 1024
            gl.texStorage3D(TA, 10 if W == 512 else 11, gl.RGBA8, W, H, len(pics))
            one, a, b = gl.createTexture(), gl.createFramebuffer(), gl.createFramebuffer()
            for i, (w, h, px) in enumerate(pics):          # the graphics card stretches each to one size
                gl.bindTexture(T2, one)
                gl.texImage2D(T2, 0, RGBA, w, h, 0, RGBA, U8, give(px))
                gl.bindFramebuffer(gl.READ_FRAMEBUFFER, a)
                gl.framebufferTexture2D(gl.READ_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, T2, one, 0)
                gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, b)
                gl.framebufferTextureLayer(gl.DRAW_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, self.pics, 0, i)
                gl.blitFramebuffer(0, 0, w, h, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.LINEAR)
            gl.bindFramebuffer(gl.FRAMEBUFFER, None)
            gl.deleteTexture(one)
            gl.deleteFramebuffer(a)
            gl.deleteFramebuffer(b)
            gl.bindTexture(TA, self.pics)
            gl.generateMipmap(TA)
            for k, v in ((gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR), (gl.TEXTURE_MAG_FILTER, gl.LINEAR), (gl.TEXTURE_WRAP_S, gl.REPEAT), (gl.TEXTURE_WRAP_T, gl.REPEAT)):
                gl.texParameteri(TA, k, v)
            an = gl.getExtension('EXT_texture_filter_anisotropic')
            if an:
                gl.texParameterf(TA, an.TEXTURE_MAX_ANISOTROPY_EXT, 8)
        n = 1024 if self.sheet else 1
        gl.bindTexture(T2, self.lmap)
        gl.texImage2D(T2, 0, gl.RGB, n, n, 0, gl.RGB, U8, give(self.sheet or bytes(3)))
        for k, v in ((gl.TEXTURE_MIN_FILTER, gl.LINEAR), (gl.TEXTURE_MAG_FILTER, gl.LINEAR), (gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE), (gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)):
            gl.texParameteri(T2, k, v)

    def patch(self, first, v):
        """Redraw a few vertices of the level: a door that moved, glass that broke."""
        gl = self.gl
        gl.bindBuffer(gl.ARRAY_BUFFER, self.wbuf)
        gl.bufferSubData(gl.ARRAY_BUFFER, first * 48, self._f32(v))

    # --- instances
    def box(self, o, f, l, u, c, s, col, mat=0.0, kind='box'):
        """Shape centred at local point c, size s, in the frame (o; f, l, u). mat 1 glows."""
        a, b, d = s
        x, y, z = c
        self.inst[kind].extend((f[0] * a, f[1] * a, f[2] * a, l[0] * b, l[1] * b, l[2] * b, u[0] * d, u[1] * d, u[2] * d,
                                o[0] + f[0] * x + l[0] * y + u[0] * z, o[1] + f[1] * x + l[1] * y + u[1] * z,
                                o[2] + f[2] * x + l[2] * y + u[2] * z, col[0], col[1], col[2], mat))

    def ball(self, p, d, col, mat=0.0):
        self.inst['ball'].extend((d, 0, 0, 0, d, 0, 0, 0, d, p[0], p[1], p[2], col[0], col[1], col[2], mat))

    def bone(self, a, b, w, col, mat=0.0):
        """Rounded limb segment between two points."""
        dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        ln = sqrt(dx * dx + dy * dy + dz * dz) or 1.0
        x, y, z = dx / ln, dy / ln, dz / ln
        k = sqrt(x * x + y * y)
        gx, gy = (-y / k * w, x / k * w) if k > .01 else (w, 0.0)
        ex, ey, ez = y * 0 - z * gy, z * gx - 0, x * gy - y * gx
        self.inst['cyl'].extend((dx, dy, dz, gx, gy, 0, ex, ey, ez, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2, *col, mat))
        self.ball(b, w * 1.06, col, mat)

    def gun(self, o, f, l, u, wid, k=1.0, at=(0, 0, 0)):
        self.box(o, f, l, u, at, (k, k, k), (1, 1, 1), 0, wid)

    def shield(self, o, f, l, u, at, k):
        x, y, z = at
        for p, s, col in (((0, 0, 0), (1.0, 21, 34), (.10, .115, .14)), ((.5, 0, 0), (.6, 18, 31), (.16, .18, .21)), ((.6, 0, 9.5), (.9, 11, 4.4), (.35, .45, .5)), ((.9, 0, -4), (.5, 13, 3), (.75, .75, .72)),
                          ((-.6, 0, -4), (.5, 16, 20), (.23, .22, .19)), ((-.7, 0, 9.5), (.5, 13, 6), (.30, .30, .30)), ((-.9, 0, 9.5), (.5, 11, 4.4), (.62, .74, .78)), ((-2.4, 0, -5), (1.2, 1.6, 9), (.30, .30, .30)),
                          ((-.6, 9.6, 0), (.5, .8, 32), (.36, .36, .36)), ((-.6, -9.6, 0), (.5, .8, 32), (.36, .36, .36))):
            self.box(o, f, l, u, (x + p[0] * k, y + p[1] * k, z + p[2] * k), tuple(c * k for c in s), col, .1)

    TONES = ((1.08, 1.05, 1.02), (.94, .90, .86), (.66, .58, .52), (.46, .38, .33), (.82, .74, .66), (1.0, .95, .88))

    def rider(self, r, t, held, me=False):
        """Queue a soldier. `me` draws only the shadow."""
        if me and not self.due:                               # only its shadow shows, and that is not redrawn this time
            return
        out, g, W = soldier.pose(r, t, held)
        self.squad.append((r.team, out, self.TONES[sum(map(ord, r.name)) % 6], me, (r.m.x, r.m.y, r.m.z)))
        keep = self.inst
        if me:
            self.inst = self.own
        self.gun(g, *W, model(r, held), .85)
        if r.shield:
            self.shield(g, *W, (9, 5, -4), 1.0) if r.up else self.shield((r.m.x - W[0][0] * 13, r.m.y - W[0][1] * 13, r.m.z + (4 if r.m.ducked else 10)), *W, (0, 0, 0), .9)
        self.inst = keep
        r.last_pose = (out, held)
        if r.flash > t - .04 and held != 'knife' and held not in r.sil and not me:
            self.box(g, *W, (44, 0, 1), (16, 5, 5), (1, .72, .35), 1, 'ball')
            self.lights.append((*soldier.at(g, W, 48, 0, 1), 300, (5, 3.1, 1.3)))
        return g, W

    def fallen(self, team, mats, name, pos):
        self.squad.append((team, mats, self.TONES[sum(map(ord, name)) % 6], False, pos))

    def cannon(self, t, now, busy):
        """The gun on a tower roof, swinging to its target."""
        o = (t['x'], t['y'], t['z1'] + 92)
        c, s = cos(t['yaw']), sin(t['yaw'])
        back = max(0.0, 1 - (now - t.get('fired', -9)) * 1.6) ** 2 * 55
        e = .16
        f, l, u = (c * cos(e), s * cos(e), sin(e)), (-s, c, 0), (-c * sin(e), -s * sin(e), cos(e))
        q = (c, s, 0), l, (0, 0, 1)
        for y in (-96, 96):
            self.box(o, *q, (0, y, -24), (150, 20, 120), STEEL, .1)
            self.box(o, *q, (0, y, 0), (46, 34, 46), BRASS, .1, 'ball')
        k = -back
        self.box(o, f, l, u, (40 + k, 0, 0), (330, 124, 124), (.20, .21, .23), .1, 'cyl')
        self.box(o, f, l, u, (212 + k, 0, 0), (30, 146, 146), BRASS, .1, 'cyl')
        self.box(o, f, l, u, (60 + k, 0, 0), (26, 138, 138), BRASS, .1, 'cyl')
        self.box(o, f, l, u, (-60 + k, 0, 0), (30, 140, 140), BRASS, .1, 'cyl')
        self.box(o, f, l, u, (-126 + k, 0, 0), (120, 124, 124), (.20, .21, .23), .1, 'ball')
        self.box(o, f, l, u, (229 + k, 0, 0), (3, 108, 108), (.02, .02, .02), .2, 'cyl')
        if back > 25:
            self.box(o, f, l, u, (290, 0, 0), (170, 110, 110), (1, .7, .35), 1, 'ball')

    # --- the frame
    def _pass(self, fb, size, prog, tex, **uni):
        """Full-screen pass. `tex`: list of (uniform, texture)."""
        gl = self.gl
        gl.bindFramebuffer(gl.FRAMEBUFFER, fb)
        gl.viewport(0, 0, *size)
        p, u = prog
        gl.useProgram(p)
        for i, (n, t) in enumerate(tex):
            gl.activeTexture(gl.TEXTURE0 + i)
            gl.bindTexture(gl.TEXTURE_2D, t)
            gl.uniform1i(u[n], i)
        for n, v in uni.items():
            (gl.uniform1f if isinstance(v, (int, float)) else gl.uniform2f if len(v) == 2 else gl.uniform3f)(u[n], *((v,) if isinstance(v, (int, float)) else v))
        gl.bindVertexArray(self.empty)
        gl.drawArrays(gl.TRIANGLES, 0, 3)

    def frame(self, eye, yaw, pitch, roll, fov, t, gun):
        gl, cv = self.gl, self.cv
        if cv.clientWidth < 8 or cv.clientHeight < 8:
            return
        k = self.lines * self.scale / min(cv.clientHeight, cv.clientWidth)      # fixed line count, whatever the window
        k = min(k, 2560 / max(cv.clientHeight, cv.clientWidth))
        w, h = int(cv.clientWidth * k + .5), int(cv.clientHeight * k + .5)
        if cv.width != w or cv.height != h:
            cv.width, cv.height = w, h
        if self.size != (w, h, self.quality):
            self._targets(w, h)
        hq = self.quality
        cp = cos(pitch)
        F = (cos(yaw) * cp, sin(yaw) * cp, sin(pitch))
        R = (sin(yaw), -cos(yaw), 0)
        U = cross(R, F)
        if roll:
            a, b = cos(roll), sin(roll)
            R, U = tuple(R[i] * a + U[i] * b for i in range(3)), tuple(U[i] * a - R[i] * b for i in range(3))
        ty = tan(radians(fov) / 2) * .75                      # fov is quoted for a 4:3 frame
        tx = ty * w / h
        V = view(eye, F, R, U)
        world_bins, self.inst = self.inst, self._bins()

        # 1. live shadows around the camera
        c = [eye[i] + F[i] * NEAR_R * .55 for i in range(3)]
        lc = [sum(ax[i] * c[i] for i in range(3)) * (-1 if k == 2 else 1) for k, ax in enumerate(self.light)]
        tex = 2 * NEAR_R / self.near_n
        lc = [floor(lc[0] / tex) * tex, floor(lc[1] / tex) * tex, lc[2]]
        SN = self._f32(mul(_ortho([lc[0] - NEAR_R, lc[1] - NEAR_R, lc[2] - 2200], [lc[0] + NEAR_R, lc[1] + NEAR_R, lc[2] + 4200]), self.lview))
        near = (c[0], c[1], NEAR_R * 1.5 + (900 if self.desert else 2600))
        if self.due or not self.SN:                           # every other frame is enough for shadows
            self._shade(SN, near, t, world_bins)
        else:
            self._draw(world_bins, False)
        SN = self.SN
        self.due = not self.due
        self._lamps(SN, eye, t)
        gl.disable(gl.DEPTH_TEST)

        # 2. sky and cloud at half size
        self._pass(self.f_sky, self.half, self.sky, [('nz', self.noise)], eye=eye, F=F, R=tuple(c * tx for c in R),
                   U=tuple(c * ty for c in U), t=t, floorZ=self.floor, hq=hq, desert=self.desert, sea=self.sea)

        # 3. the scene, multisampled
        self._pass(self.f_ms, (w, h), self.copy, [('a', self.t_sky)])
        gl.enable(gl.DEPTH_TEST)
        gl.clear(gl.DEPTH_BUFFER_BIT)
        VP = self._f32(mul(persp(tx, ty, 6.0, FAR), V))
        self._use(self.prog, VP, 0)
        gl.bindVertexArray(self.wvao)
        ux, uy = sqrt(1 + tx * tx), sqrt(1 + ty * ty)

        def seen(c, r):
            d = (c[0] - eye[0], c[1] - eye[1], c[2] - eye[2])
            z = d[0] * F[0] + d[1] * F[1] + d[2] * F[2]
            return z > -r and abs(d[0] * R[0] + d[1] * R[1] + d[2] * R[2]) < z * tx + r * ux and \
                abs(d[0] * U[0] + d[1] * U[1] + d[2] * U[2]) < z * ty + r * uy
        planes = []                                           # the edges of the view, as (normal, distance)
        for tn, side, k in ((tx, R, ux), (ty, U, uy)):
            for s in (-1, 1):
                q = [(F[i] * tn + side[i] * s) / k for i in range(3)]
                planes += (*q, -sum(q[i] * eye[i] for i in range(3)))
        a0, b0, c0, d0, a1, b1, c1, d1, a2, b2, c2, d2, a3, b3, c3, d3 = planes
        fx, fy, fz = F
        here = fx * eye[0] + fy * eye[1] + fz * eye[2]
        vis = [(fx * x + fy * y + fz * z, s, e) for s, e, x, y, z, r in self.parts
               if a0 * x + b0 * y + c0 * z + d0 > -r and a1 * x + b1 * y + c1 * z + d1 > -r and a2 * x + b2 * y + c2 * z + d2 > -r
               and a3 * x + b3 * y + c3 * z + d3 > -r and fx * x + fy * y + fz * z - here > -r]
        vis.sort()                                            # nearest first, so hidden walls are never painted
        call, T = gl.drawArrays, gl.TRIANGLES
        for _, s, e in vis:
            call(T, s, e - s)
        self._use(self.iprog, VP, 0)
        self._draw(world_bins, True, False)
        self._use(self.sprog, VP, 0)
        self._squad(self.sprog, None, None, seen)
        if self.desert:
            self._smoke(self.dust, VP, R, U, eye, t, (1 / w, 1 / h), hq)
        if self.puffs:
            self._smoke(self.puff, VP, R, U, eye, t, (1 / w, 1 / h), hq)
        gl.bindFramebuffer(gl.READ_FRAMEBUFFER, self.f_ms)
        gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, self.f_res)
        if hq > 0:
            gl.blitFramebuffer(0, 0, w, h, 0, 0, w, h, gl.DEPTH_BUFFER_BIT, gl.NEAREST)
        if gun:
            gl.bindFramebuffer(gl.FRAMEBUFFER, self.f_ms)
            gun(eye, F, tuple(-c for c in R), U)
            gl.clear(gl.DEPTH_BUFFER_BIT)
            VP = self._f32(mul(persp(.56 * w / h, .56, 1.0, 300.0), V))
            self._use(self.iprog, VP, 1)
            self._draw(self.inst)
            if self.mine:
                self._use(self.sprog, VP, 1)
                self._bones(self.sprog, self.mine[1], self.mine[2])
                gl.bindVertexArray(self.kit[self.mine[0]][0])
                gl.drawElements(gl.TRIANGLES, self.kit[self.mine[0]][2], gl.UNSIGNED_SHORT, 0)
                gl.bindVertexArray(None)
            gl.bindFramebuffer(gl.READ_FRAMEBUFFER, self.f_ms)
            gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, self.f_res)
        gl.blitFramebuffer(0, 0, w, h, 0, 0, w, h, gl.COLOR_BUFFER_BIT, gl.NEAREST)
        gl.disable(gl.DEPTH_TEST)
        self.clear()
        self.own = self._bins()
        self.squad, self.lights, self.mine = [], [], None
        self.puffs = array('f')

        # 4. occlusion, glow, shafts
        if hq > 1:
            self._pass(self.f_ao, self.half, self.aop, [('dp', self.t_dep)], tn=(tx, ty))
        sf = sum(SUN[i] * F[i] for i in range(3))
        on, sun = 0.0, (.5, .5)
        if hq > 0 and sf > .15:
            sun = (sum(SUN[i] * R[i] for i in range(3)) / sf / tx * .5 + .5, sum(SUN[i] * U[i] for i in range(3)) / sf / ty * .5 + .5)
            on = min(1.0, (sf - .15) * 2.5)
        self._pass(self.f_b[0], self.quart, self.bright, [('a', self.t_col)], sun=sun, on=on)
        qx, qy = self.quart
        self._pass(self.f_b[1], self.quart, self.blur, [('a', self.t_b[0])], d=(1 / qx, 0))
        self._pass(self.f_b[0], self.quart, self.blur, [('a', self.t_b[1])], d=(0, 1 / qy))
        ex, ey = self.eighth
        self._pass(self.f_b[3], self.eighth, self.blur, [('a', self.t_b[0])], d=(1.5 / ex, 0))
        self._pass(self.f_b[2], self.eighth, self.blur, [('a', self.t_b[3])], d=(0, 1.5 / ey))

        # 5. tone map to the screen
        self._pass(None, (w, h), self.post, [('a', self.t_col), ('b1', self.t_b[0]), ('b2', self.t_b[2]), ('ao', self.t_ao)],
                   t=t % 10, ex=self.ex, aoOn=1 if hq > 1 else 0, px=(1 / w, 1 / h))
        gl.activeTexture(gl.TEXTURE0)

    def _shade(self, SN, near, t, bins):
        gl = self.gl
        self.SN = SN
        self._cast(self.near_fb, self.near_n, SN, t, near)
        gl.useProgram(self.idepth[0])
        gl.uniformMatrix4fv(self.idepth[1]['VP'], False, SN)
        self._draw(self.own)
        self._draw(bins)
        self._squad(self.sdepth, SN, near)

    def _bones(self, prog, mats, tone=None):
        self.bones.assign(mats)
        self.gl.uniform4fv(prog[1]['J'], self.bones)
        if tone and 'tint' in prog[1]:
            self.gl.uniform3f(prog[1]['tint'], *tone)

    def _squad(self, prog, VP, near, seen=None):
        gl = self.gl
        if VP:
            gl.useProgram(prog[0])
            gl.uniformMatrix4fv(prog[1]['VP'], False, VP)
        for team, mats, tone, me, p in self.squad:
            if seen and (me or not seen(p, 60)) or near and (abs(p[0] - near[0]) > near[2] or abs(p[1] - near[1]) > near[2]):
                continue
            self._bones(prog, mats, tone)
            gl.bindVertexArray(self.kit[team][0])
            gl.drawElements(gl.TRIANGLES, self.kit[team][1], gl.UNSIGNED_SHORT, 0)
        gl.bindVertexArray(None)

    def _smoke(self, prog, VP, R, U, eye, t, px, hq):
        """Soft see-through puffs: dust, gun smoke, haze. Farthest first."""
        gl, a = self.gl, self.puffs
        moving = prog is self.puff
        q = [] if not moving else sorted((a[i:i + 8] for i in range(0, min(len(a), 2400), 8)), key=lambda b: -((b[0] - eye[0]) ** 2 + (b[1] - eye[1]) ** 2))
        flat = array('f')
        for b in q:
            flat.extend(b)
        p, u = prog
        gl.useProgram(p)
        gl.uniformMatrix4fv(u['VP'], False, VP)
        gl.uniform3f(u['R'], *R)
        gl.uniform3f(u['U'], *U)
        gl.uniform3f(u['eye'], *eye)
        gl.uniform2f(u['px'], *px)
        gl.uniform1f(u['t'], t)
        gl.uniform1f(u['hq'], hq)
        if not moving:
            gl.uniform1f(u['clock'], self.clock)
        for i, (n, tex) in enumerate((('dp', self.t_dep), ('nz', self.noise))):
            gl.activeTexture(gl.TEXTURE0 + i)
            gl.bindTexture(gl.TEXTURE_2D, tex)
            gl.uniform1i(u[n], i)
        gl.enable(gl.BLEND)
        gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ZERO, gl.ONE)
        gl.depthMask(False)
        gl.bindVertexArray(self.pvao if moving else self.dvao)
        if moving:
            gl.bindBuffer(gl.ARRAY_BUFFER, self.pbuf)
            gl.bufferSubData(gl.ARRAY_BUFFER, 0, self._f32(flat))
        gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, len(flat) // 8 if moving else self.dn)
        gl.depthMask(True)
        gl.disable(gl.BLEND)

    def puff_at(self, x, y, z, size, col, a):
        self.puffs.extend((x, y, z, size, *col, a))

    def _use(self, prog, VP, plain):
        gl, (p, u) = self.gl, prog
        gl.useProgram(p)
        gl.uniformMatrix4fv(u['VP'], False, VP)
        gl.uniform1f(u['plain'], plain)

    def _lamps(self, SN, eye, t):
        """Once a frame: textures, sun, lamps and air, the same for every scene shader."""
        gl = self.gl
        T2, TA = gl.TEXTURE_2D, gl.TEXTURE_2D_ARRAY
        texs = (('map', T2, self.far_tex), ('mapN', T2, self.near_tex), ('nz', T2, self.noise),
                ('ta', TA, self.tiles[0]), ('tb', TA, self.tiles[1]), ('vol', gl.TEXTURE_3D, self.vol), ('pics', TA, self.pics), ('lmap', T2, self.lmap))
        for i, (_, kind, tex) in enumerate(texs):             # places 8 and up, out of the way of the full-screen passes
            gl.activeTexture(gl.TEXTURE8 + i)
            gl.bindTexture(kind, tex)
        gl.activeTexture(gl.TEXTURE0)
        near = self.lights[:4] + sorted((q for q in getattr(self.world, 'lamps', ()) if abs(q[0] - eye[0]) + abs(q[1] - eye[1]) < 2400),
                                        key=lambda q: (q[0] - eye[0]) ** 2 + (q[1] - eye[1]) ** 2)
        pos, col = array('f', bytes(128)), array('f', bytes(96))
        for i, q in enumerate(near[:8]):
            fl = 1 if i < len(self.lights) else 1 + .07 * sin(t * 11 + q[0]) + .05 * sin(t * 23 + q[1])
            pos[i * 4:i * 4 + 4] = array('f', q[:4])
            col[i * 3:i * 3 + 3] = array('f', [c * fl for c in q[4]])
        pos, col = self._f32(pos), self._f32(col)
        on = bool(self.vbox and self.hdr)
        for p, u in (self.prog, self.iprog, self.sprog):
            gl.useProgram(p)
            for i, (n, _, _) in enumerate(texs):
                gl.uniform1i(u[n], 8 + i)
            gl.uniformMatrix4fv(u['SH'], False, self.SH)
            gl.uniformMatrix4fv(u['SN'], False, SN)
            gl.uniform3f(u['eye'], *eye)
            for n, v in (('t', t), ('floorZ', self.floor), ('desert', self.desert), ('sea', self.sea), ('own', 1.0 if self.sheet else 0.0), ('hq', self.quality), ('volOn', on)):
                gl.uniform1f(u[n], v)
            if on:
                gl.uniform3f(u['vlo'], *self.vbox[0])
                gl.uniform3f(u['vhi'], *self.vbox[1])
            gl.uniform4f(u['fl'], 0, 0, 0, self.shade)
            gl.uniform4fv(u['lp'], pos)
            gl.uniform3fv(u['lc'], col)

    def _draw(self, bins, show=True, send=True):
        """Draw queued shapes. The scene draws the same ones as the shadow map did, so they are sent once."""
        gl = self.gl
        for kind, a in bins.items():
            if not a:
                continue
            vao, buf, verts, most = self.vaos.get(kind) or self._shape(kind)
            n = min(len(a) // 16, most)
            gl.bindVertexArray(vao)
            if send:
                sub = self.ijs.subarray(0, n * 16)
                sub.assign(a[:n * 16])
                gl.bindBuffer(gl.ARRAY_BUFFER, buf)
                gl.bufferSubData(gl.ARRAY_BUFFER, 0, sub)
            if show:
                gl.drawArraysInstanced(gl.TRIANGLES, 0, verts, n)


def _ortho(lo, hi):
    return [2 / (hi[0] - lo[0]), 0, 0, 0, 0, 2 / (hi[1] - lo[1]), 0, 0, 0, 0, -2 / (hi[2] - lo[2]), 0,
            -(hi[0] + lo[0]) / (hi[0] - lo[0]), -(hi[1] + lo[1]) / (hi[1] - lo[1]), (hi[2] + lo[2]) / (hi[2] - lo[2]), 1]


def _obj(**kw):
    from js import Object
    from pyodide.ffi import to_js
    return to_js(kw, dict_converter=Object.fromEntries)

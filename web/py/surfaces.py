"""High-resolution materials, painted once by the graphics card into 1024 x 1024 tiles with full
mip chains: colour + height in one stack, normal + roughness + crevice shade in another."""

LAYERS = ('plaster', 'brick', 'sand', 'paving', 'ashlar', 'plank', 'cliff', 'gravel', 'weave', 'tile')
SIZE = (160, 96, 128, 192, 192, 104, 420, 96, 40, 52)            # inches covered by one tile
DEPTH = (.55, 1.1, 1.0, 2.0, 1.5, .55, 16.0, 1.5, .22, .22)      # height range in inches
V = '''#version 300 es
out vec2 q;void main(){q=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(q*2.-1.,0.,1.);}'''
GEN = '''#version 300 es
precision highp float;precision highp int;precision highp sampler2D;precision highp sampler2DArray;
in vec2 q;out vec4 o;uniform sampler2D nz;uniform int L,normal;uniform sampler2DArray ta;uniform float slope;
float lat(vec2 i,float k,float s){i=mod(i,k);return texelFetch(nz,ivec2(mod(i+vec2(s*37.,s*91.),256.)),0).r;}
float pn(vec2 u,float k,float s){vec2 p=u*k,i=floor(p),f=p-i;f=f*f*(3.-2.*f);
 return mix(mix(lat(i,k,s),lat(i+vec2(1,0),k,s),f.x),mix(lat(i+vec2(0,1),k,s),lat(i+1.,k,s),f.x),f.y);}
float pn2(vec2 u,vec2 k,float s){vec2 p=u*k,i=floor(p),f=p-i;f=f*f*(3.-2.*f);
 #define LT(a) texelFetch(nz,ivec2(mod(mod(i+a,k)+vec2(s*37.,s*91.),256.)),0).r
 return mix(mix(LT(vec2(0)),LT(vec2(1,0)),f.x),mix(LT(vec2(0,1)),LT(vec2(1,1)),f.x),f.y);}
float pf(vec2 u,float k,float s){float a=.5,r=0.;for(int i=0;i<6;i++){r+=a*pn(u,k,s+float(i));k*=2.;a*=.5;}return r/.984;}
vec4 vor(vec2 u,float k,float s){vec2 p=u*k,i=floor(p),f=p-i;float a=9.,b=9.;vec2 id=vec2(0);
 for(int y=-1;y<2;y++)for(int x=-1;x<2;x++){vec2 g=vec2(x,y);vec2 c=vec2(lat(i+g,k,s),lat(i+g,k,s+3.))*.82+.09;
  float d=length(g+c-f);if(d<a){b=a;a=d;id=vec2(lat(i+g,k,s+5.),lat(i+g,k,s+7.));}else if(d<b)b=d;}return vec4(a,b,id);}
float rough;
vec4 gen(vec2 u){vec3 c=vec3(.8);float h=.5;rough=.9;float fine=pn(u,256.,1.),grit=pf(u,48.,2.);
 if(L==0){float big=pf(u,4.,1.);vec2 w=u+.02*vec2(pn(u,9.,4.),pn(u,9.,5.));float tr=pn2(w,vec2(9.,40.),3.)*.5+pn2(w,vec2(30.,14.),6.)*.5;
  float cr=abs(pf(u+.03*pf(u,6.,8.),4.,9.)-.5);float crack=(1.-smoothstep(.0,.0045,cr))*smoothstep(.62,.72,pn(u,5.,11.))*.7;
  vec4 v=vor(u,46.,12.);float pit=(1.-smoothstep(.03,.05+.2*v.w*v.w,v.x))*step(.88,v.z);
  h=.55+(big-.5)*.5+(tr-.5)*.30+(grit-.5)*.30-crack*.35-pit*.3;
  c=vec3(.80,.79,.77)*(.80+.24*big+.14*(tr-.5)+.18*(grit-.5));c*=mix(vec3(1),vec3(.86,.78,.68),smoothstep(.45,.75,pf(u,6.,14.)));
  c*=1.-.55*crack-.35*pit;c*=.95+.1*fine;rough=.92;}
 else if(L==1){vec2 g=u*vec2(6.,14.);float r=floor(g.y);g.x+=.5*mod(r,2.)+.12*lat(vec2(r,0.),14.,3.);vec2 id=vec2(mod(floor(g.x),6.),r);
  vec2 f=fract(g)-.5;f+=.05*(vec2(pn(u,24.,3.),pn(u,24.,4.))-.5);vec2 d=vec2((.5-abs(f.x))*16.,(.5-abs(f.y))*6.9);float e=min(d.x,d.y)+(grit-.5)*1.1;
  float b=smoothstep(.35,1.15,e);float a=lat(id,64.,5.),a2=lat(id,64.,9.);float w=pf(u,20.,6.);
  h=b*(.62+.25*a+.30*(w-.5))+.16*grit;c=mix(vec3(.60,.52,.43)*(.7+.5*grit),mix(vec3(.80,.55,.38),vec3(.70,.60,.46),a2)*(.68+.35*a+.45*(w-.5)),b);
  float straw=smoothstep(.73,.8,pn2(u,vec2(40.,150.),7.));c=mix(c,vec3(.80,.70,.48),straw*b*.4);rough=.95;}
 else if(L==2){float wp=pf(u,3.,2.);float y=u.y*15.+2.6*wp+.7*pn(u,8.,4.);float s=fract(y);float rip=s<.68?smoothstep(0.,.68,s):1.-smoothstep(.68,1.,s);
  rip*=smoothstep(.25,.6,pf(u,4.,6.));vec4 v=vor(u,30.,8.);float peb=smoothstep(.26,.10,v.x)*step(.93,v.z);
  h=.28+.34*rip+.20*(wp-.5)+.10*(grit-.5)+.06*fine+peb*.4;c=vec3(.82,.78,.71)*(.84+.12*rip+.16*(wp-.5)+.10*(grit-.5));
  c*=.90+.20*fine;c=mix(c,mix(vec3(.55,.48,.41),vec3(.80,.74,.66),v.w),peb*.8);rough=.97;}
 else if(L==3){vec2 w=u+.012*(vec2(pn(u,14.,3.),pn(u,14.,4.))-.5);vec4 v=vor(w,6.,5.);float e=(v.y-v.x)+(grit-.5)*.06;float b=smoothstep(.035,.13,e);
  float wn=pf(u,14.,7.);vec4 p=vor(u,60.,9.);float pit=(1.-smoothstep(.03,.05+.28*p.w*p.w,p.x+.2*(grit-.5)))*step(.80,p.z);
  float ck=(1.-smoothstep(0.,.010,abs(pf(u,7.,15.)-.5)))*step(.6,v.w)*b;
  h=b*(.62+.20*v.z+.26*(wn-.5)-.16*pit-.22*ck)+(1.-b)*(.14+.18*grit);
  c=mix(vec3(.66,.58,.48)*(.7+.5*grit)*(.9+.2*fine),mix(vec3(.80,.74,.66),vec3(.66,.63,.60),v.w)*(.66+.32*v.z+.55*(wn-.5)+.12*(fine-.5)),b);c*=1.-.3*pit*b-.5*ck;
  rough=mix(.97,.70+.25*wn,b);}
 else if(L==4){vec2 g=u*vec2(4.,8.);float r=floor(g.y);g.x+=.5*mod(r,2.)+.25*lat(vec2(r,1.),8.,3.);vec2 id=vec2(mod(floor(g.x),4.),r),f=fract(g)-.5;
  vec2 d=vec2((.5-abs(f.x))*48.,(.5-abs(f.y))*24.)+(grit-.5)*1.8;float e=min(d.x,d.y);float b=smoothstep(.25,1.5,e),chis=smoothstep(1.5,5.,e);
  float a=lat(id,64.,6.),a2=lat(id,64.,8.);float w=pf(u,10.,9.);float bed=pn2(u+vec2(0,.01*w),vec2(3.,70.),4.+floor(a*5.));vec4 p=vor(u,52.,10.);float pit=(1.-smoothstep(.03,.05+.3*p.w*p.w,p.x+.25*(grit-.5)))*step(.74,p.z);
  h=b*(.52+.10*chis+.16*a+.30*(w-.5)+.10*(bed-.5)-.18*pit)+.10*grit;
  c=mix(vec3(.60,.53,.44)*(.6+.5*grit),mix(vec3(.84,.76,.64),vec3(.76,.70,.62),a2)*(.70+.24*a+.45*(w-.5)+.16*(bed-.5)+.12*(fine-.5)),b);c*=1.-.32*pit*b;rough=.9;}
 else if(L==5){float p=floor(u.x*4.);float id=lat(vec2(p,0.),4.,3.);vec2 f=vec2(fract(u.x*4.),fract(u.y+id));vec2 v=vec2(u.x,u.y);
  float cut=lat(vec2(p,2.),4.,8.);vec4 kn=vor(vec2(u.x,u.y)+.01,4.,20.+p);float kd=length((fract(vec2(u.x*4.,u.y*2.+id))-vec2(.3+.4*id,.5))*vec2(1.,3.2));
  float ring=smoothstep(.55,.0,kd);float g=pn2(v+vec2(.012*pn(u,6.,4.)+.02*ring,0.),vec2(128.,3.),6.),g2=pn2(v+vec2(.006*pn(u,9.,5.),0.),vec2(232.,7.),9.),lo=pn2(v,vec2(20.,2.),7.);
  float gap=smoothstep(.0,.030,min(f.x,1.-f.x))*smoothstep(0.,.006,min(f.y,1.-f.y));float split=smoothstep(.80,.86,pn2(v,vec2(64.,2.),12.));
  float knot=smoothstep(.13,.05,kd);vec2 n=vec2(min(abs(f.x-.18),abs(f.x-.82))*26.,min(f.y,1.-f.y)*104.-3.);float nail=smoothstep(.75,.45,length(n));
  h=gap*(.60+.22*(g-.5)+.18*(g2-.5)+.12*(id-.5)-.35*split)+nail*.12;
  c=vec3(.80,.77,.73)*(.70+.24*id+.40*(g-.5)+.26*(g2-.5)+.20*(lo-.5));c=mix(c,vec3(.34,.24,.17),knot*.8);c*=mix(.25,1.,gap)*(1.-.5*split);c=mix(c,vec3(.24,.19,.17),nail);
  rough=mix(.72+.2*g,.5,nail);}
 else if(L==6){float wp=pf(u,3.,3.);float y=u.y+.07*(wp-.5);float st=pn2(vec2(u.x,y),vec2(2.,22.),4.),st2=pn2(vec2(u.x,y),vec2(5.,64.),5.);float f1=pf(u,8.,6.);
  vec2 w=u+.04*(vec2(pf(u,8.,9.),pf(u,8.,10.))-.5);vec4 v=vor(w,7.,7.);float ck=mix(1.,smoothstep(.0,.07+.1*f1,v.y-v.x+.12*(f1-.5)),smoothstep(.45,.6,pf(u,5.,12.)));
  h=.12+.42*smoothstep(.3,.62,st)+.12*st2+.40*(f1-.4)*1.0;h*=mix(.55,1.,ck);c=mix(vec3(.74,.60,.48),vec3(.86,.77,.66),st)*(.62+.35*st2+.5*(f1-.35));c*=mix(.62,1.,ck);c*=.92+.16*fine;rough=.95;}
 else if(L==7){float b=.22+.3*(pf(u,8.,2.)-.4)+.12*grit;c=vec3(.66,.58,.49)*(.72+.45*grit)*(.9+.2*fine);h=b;
  for(int i=0;i<3;i++){float k=i==0?13.:i==1?27.:54.;vec4 v=vor(u,k,3.+float(i)*4.);float r=.22+.20*v.w;float s=smoothstep(r,r*.35,v.x)*step(i==0?.62:.42,v.z);float t=b*.6+s*(i==0?.75:i==1?.42:.24);
   if(t>h){h=t;c=mix(vec3(.80,.72,.62),vec3(.55,.52,.50),v.w)*(.72+.34*s)*(.86+.28*grit);}}rough=.95;}
 else if(L==8){vec2 g=u*40.;float ov=mod(floor(g.x)+floor(g.y),2.);vec2 f=fract(g)-.5;float a=sqrt(max(0.,1.-3.6*f.x*f.x)),b=sqrt(max(0.,1.-3.6*f.y*f.y));float yarn=pn2(u,vec2(240.,80.),3.);
  h=mix(a*.62+.38*(1.-4.*f.y*f.y)*a,b*.62+.38*(1.-4.*f.x*f.x)*b,ov);h=h*.75+.2*yarn;c=vec3(.82)*(.50+.50*h)*(.86+.28*pf(u,10.,5.));rough=.97;}
 else{vec2 g=u*4.,id=floor(g),f=fract(g)-.5;float e=.5-max(abs(f.x),abs(f.y));float b=smoothstep(.012,.035,e+(grit-.5)*.02);
  float st=max(max(abs(f.x),abs(f.y)),(abs(f.x)+abs(f.y))*.7071),st2=min(max(abs(f.x),abs(f.y)),(abs(f.x)+abs(f.y))*.7071);
  float in1=1.-smoothstep(.29,.30,st2),in2=1.-smoothstep(.19,.20,st2),dot1=1.-smoothstep(.07,.08,length(f));
  vec3 gl=mix(vec3(.95),vec3(.30,.50,.62),in1);gl=mix(gl,vec3(.96,.93,.86),in2);gl=mix(gl,vec3(.80,.52,.20),dot1);
  float a=lat(id,4.,6.);c=mix(vec3(.55,.51,.46),gl*(.82+.18*a)*(.9+.2*pf(u,8.,4.)),b);float chip=smoothstep(.72,.78,pf(u,12.,9.));c=mix(c,vec3(.70,.55,.42),chip*b);
  h=b*(.75+.08*a-.25*chip);rough=mix(.95,mix(.16+.12*grit,.85,chip),b);}
 return vec4(clamp(c,0.,1.),clamp(h,0.,1.));}
void main(){if(normal==0){o=gen(q);return;}gen(q);vec2 e=vec2(1./1024.,0.);
 #define HH(d,l) textureLod(ta,vec3(q+d,float(L)),l).a
 float h=HH(vec2(0),0.);vec2 g=vec2(HH(-e.xy,0.)-HH(e.xy,0.),HH(-e.yx,0.)-HH(e.yx,0.))*slope;
 vec3 n=normalize(vec3(g,1.));float ao=clamp(1.+(h-HH(vec2(0),4.))*1.3+(h-HH(vec2(0),6.))*.9,.22,1.);o=vec4(n.xy*.5+.5,rough,ao);}
'''

/* ABCHICKEND DRAWING 웹판 - 그래픽 칩에서 도는 프로그램들.
   아이폰·맥용 DRAWING 앱의 Shaders.metal을 WebGL2로 옮긴 것이라 같은 붓은 같은 그림을 그린다.
   색은 모두 알파를 곱한 sRGB 값이고, 텍스처의 첫 줄이 종이의 맨 윗줄이다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {};

  var HEAD = '#version 300 es\nprecision highp float; precision highp int; precision highp sampler2D;\n';
  var NOISE = [
    'float hash(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }',
    'float noise(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f); return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y); }'
  ].join('\n');

  // 화면 전체(또는 가위로 자른 칸)를 덮는 네모
  var FULL_VS = HEAD + 'uniform vec4 box; uniform vec2 target; void main(){ vec2 c=vec2(gl_VertexID&1,gl_VertexID>>1); gl_Position=vec4((box.xy+c*box.zw)/target*2.-1.,0.,1.); }';

  var DAB_VS = HEAD + [
    'layout(location=0) in vec4 A; layout(location=1) in vec3 B; layout(location=2) in vec4 T; layout(location=3) in vec2 S;',
    'uniform vec2 canvas; out vec2 uv; out vec2 at; flat out float alpha; flat out float edge; flat out float seed; flat out vec3 tint;',
    'void main(){',
    ' vec2 c=vec2((gl_VertexID&1)!=0?1.:-1.,(gl_VertexID&2)!=0?1.:-1.); float squash=B.y,r=max(A.z*.5,.5),grow=(r+1.)/r;',
    ' vec2 q=c*grow*vec2(r,r*squash+(1.-squash)); float s=sin(A.w),k=cos(A.w); vec2 p=A.xy+vec2(q.x*k-q.y*s,q.x*s+q.y*k);',
    ' gl_Position=vec4(p/canvas*2.-1.,0.,1.); uv=vec2(c.x*grow,c.y*(r*squash+(1.-squash))*grow/max(r*squash,.75));',
    ' at=p+S; tint=T.rgb; alpha=B.x; edge=1./max(min(r,r*squash),.5); seed=B.z; }'
  ].join('\n');

  // 붓 끝 13가지
  var PRINTED = NOISE + '\n' + [
    'in vec2 uv; in vec2 at; flat in float alpha; flat in float edge; flat in float seed; flat in vec3 tint;',
    'uniform int tip; uniform float hardness; uniform float grain; uniform float grainScale; uniform float strokeSeed; uniform sampler2D print;',
    'const float PI=3.14159265;',
    'float printed(){ float d=length(uv),a; vec2 u=uv;',
    ' if(tip==1){ a=exp(-4.2*d*d)*smoothstep(1.,.8,d); }',
    ' else if(tip==2){ vec2 q=abs(u)-.82; float e=length(max(q,0.))/.18; a=1.-smoothstep(1.-min(edge*4.,1.),1.,e); }',
    ' else if(tip==3){ float s=noise(vec2(u.y*11.+strokeSeed*37.,strokeSeed*5.+u.x*.35)); a=(1.-smoothstep(.8,1.,d))*smoothstep(.34,.62,s); }',
    ' else if(tip==4){ float s=noise(u*5.+seed*91.)*.6+noise(u*13.+seed*57.)*.4; a=(1.-smoothstep(.55,1.,d))*smoothstep(.3,.6,s); }',
    ' else if(tip==5){ vec2 g=u*4.+seed*71.,i=floor(g),f=fract(g); float h=hash(i),r=.12+.34*hash(i+7.7); vec2 c=.5+.3*(vec2(hash(i+1.3),hash(i+3.1))-.5); a=h>.62?1.-smoothstep(r-min(edge*4.,r),r,length(f-c)):0.; a*=1.-smoothstep(.75,1.,d); }',
    ' else if(tip==6){ float w=1.-u.x*u.x; a=1.-smoothstep(w*.55-min(edge*2.,max(w,0.)*.55),w*.55+.001,abs(u.y)); a*=abs(u.x)<1.?1.:0.; }',
    ' else if(tip==7){ float w=PI/5.,f=abs(mod(atan(u.y,u.x)+seed*2.*PI+10.*w,2.*w)-w)/w,r=.4/max(.4,mix(1.,.4,f)); a=1.-smoothstep(max(0.,r-edge*3.),r,d); }',
    ' else if(tip==8){ float e=min(edge*3.,.3),ring=smoothstep(.72-e,.72,d)*(1.-smoothstep(1.-e,1.,d)),shine=1.-smoothstep(.1,.24,length(u-vec2(-.36,-.36))); a=max(max(ring,shine*.9),.16*(1.-smoothstep(.9,1.,d))); }',
    ' else if(tip==9){ float v=abs(fract((at.x+at.y)/max(grainScale*5.,3.))-.5)*2.; a=(1.-smoothstep(.86,1.,d))*(1.-smoothstep(.3,.45,v)); }',
    ' else if(tip==10){ float s=max(grainScale*5.,3.); vec2 g=fract(at/s)-.5; a=(1.-smoothstep(.86,1.,d))*(1.-smoothstep(.3,.3+1.2/s,length(g))); }',
    ' else if(tip==11){ a=1.-smoothstep(max(0.,1.-edge),1.,max(abs(u.x),abs(u.y))); }',
    ' else if(tip==12){ vec2 q=u*.5+.5; a=(q.x<0.||q.y<0.||q.x>1.||q.y>1.)?0.:texture(print,q).r; }',
    ' else { a=1.-smoothstep(min(hardness,1.-edge),1.+edge*.2,d); }',
    ' if(grain>0.){ vec2 p=at/max(grainScale,.5); float g=noise(p)*.55+noise(p*2.7+11.)*.45; a*=mix(1.,smoothstep(.28,.66,g),grain); }',
    ' return clamp(a*alpha,0.,1.); }'
  ].join('\n');

  // 겹치기 방식 16가지
  var BLEND = [
    'float lum(vec3 c){ return dot(c,vec3(.3,.59,.11)); }',
    'float lo(vec3 c){ return min(c.r,min(c.g,c.b)); } float hi(vec3 c){ return max(c.r,max(c.g,c.b)); }',
    'vec3 clipColor(vec3 c){ float l=lum(c),n=lo(c),x=hi(c); if(n<0.) c=l+(c-l)*l/(l-n); if(x>1.) c=l+(c-l)*(1.-l)/(x-l); return c; }',
    'vec3 setLum(vec3 c,float l){ return clipColor(c+(l-lum(c))); } float sat(vec3 c){ return hi(c)-lo(c); }',
    'vec3 setSat(vec3 c,float s){ float n=lo(c),x=hi(c); return x>n?(c-n)*s/(x-n):vec3(0); }',
    'vec3 blend(vec3 b,vec3 s,int m){',
    ' if(m==1) return b*s; if(m==2) return b+s-b*s;',
    ' if(m==3) return mix(1.-2.*(1.-b)*(1.-s),2.*b*s,vec3(lessThan(b,vec3(.5))));',
    ' if(m==4) return min(b,s); if(m==5) return max(b,s);',
    ' if(m==6) return mix(min(vec3(1),b/max(1.-s,1e-4)),vec3(0),vec3(lessThanEqual(b,vec3(0))));',
    ' if(m==7) return mix(1.-min(vec3(1),(1.-b)/max(s,1e-4)),vec3(1),vec3(greaterThanEqual(b,vec3(1))));',
    ' if(m==8){ vec3 d=mix(sqrt(b),((16.*b-12.)*b+4.)*b,vec3(lessThanEqual(b,vec3(.25)))); return mix(b+(2.*s-1.)*(d-b),b-(1.-2.*s)*b*(1.-b),vec3(lessThanEqual(s,vec3(.5)))); }',
    ' if(m==9) return mix(1.-2.*(1.-b)*(1.-s),2.*b*s,vec3(lessThan(s,vec3(.5))));',
    ' if(m==10) return abs(b-s); if(m==11) return min(vec3(1),b+s);',
    ' if(m==12) return setLum(setSat(s,sat(b)),lum(b)); if(m==13) return setLum(setSat(b,sat(s)),lum(b));',
    ' if(m==14) return setLum(s,lum(b)); if(m==15) return setLum(b,lum(s)); return s; }'
  ].join('\n');

  // 지금 긋고 있는 획을 레이어에 얹어 본다. flags: 1 획, 2 지우개, 4 투명 잠금, 8 클리핑, 16 선택, 32 아래 레이어의 획, 64 점마다 다른 색
  var PAINTED = [
    'uniform sampler2D layer; uniform sampler2D stroke; uniform sampler2D mask; uniform sampler2D base; uniform sampler2D inks; uniform sampler2D veil; uniform sampler2D baseVeil;',
    'uniform int flags; uniform float opacity; uniform float strokeOpacity; uniform float baseOpacity; uniform vec4 color;',
    'vec4 painted(vec4 c,float a,vec4 i){ vec3 ink=((flags&64)!=0&&i.a>0.)?min(i.rgb/i.a,1.):color.rgb;',
    ' if((flags&2)!=0) return (flags&4)!=0?c:c*(1.-a); if((flags&4)!=0) return vec4(c.rgb*(1.-a)+ink*a*c.a,c.a); return vec4(ink*a,a)+c*(1.-a); }',
    // 마스크가 여기를 얼마나 남기는지. 지금 긋는 획이 마스크 위에 있으면 그것까지 센다.
    'float drawn(ivec2 p){ if((flags&1313)==0) return 0.; float a=texelFetch(stroke,p,0).r*strokeOpacity; if((flags&16)!=0) a*=texelFetch(mask,p,0).r; return a; }',
    'float left(float v,float a,int on){ return 1.-((flags&on)==0?v:(flags&2)!=0?v*(1.-a):v+(1.-v)*a); }',
    'vec4 sheet(ivec2 p){ vec4 s=texelFetch(layer,p,0),i=(flags&64)!=0?texelFetch(inks,p,0):vec4(0); float a=drawn(p);',
    ' if((flags&1)!=0) s=painted(s,a,i); float k=opacity; if((flags&128)!=0) k*=left(texelFetch(veil,p,0).a,a,256);',
    ' if((flags&8)!=0){ vec4 b=texelFetch(base,p,0); if((flags&32)!=0) b=painted(b,a,i); k*=b.a*baseOpacity; if((flags&512)!=0) k*=left(texelFetch(baseVeil,p,0).a,a,1024); } return s*k; }'
  ].join('\n');

  // 작게 볼 때 가는 선이 끊기지 않게, 화면 한 점 아래에 있는 것을 모두 더한다
  var UNDER = [
    'vec4 under(sampler2D t,vec2 uv,int most){ vec2 z=vec2(textureSize(t,0)),x=dFdx(uv),y=dFdy(uv); int n=clamp(int(ceil(max(length(x*z),length(y*z))-.05)),1,most);',
    ' if(n==1) return textureLod(t,uv,0.); vec4 c=vec4(0); float f=float(n);',
    ' for(int i=0;i<n;i++) for(int j=0;j<n;j++) c+=textureLod(t,uv+x*((float(i)+.5)/f-.5)+y*((float(j)+.5)/f-.5),0.); return c/(f*f); }'
  ].join('\n');

  var QUAD_VS = HEAD + 'uniform mat3 matrix; uniform vec2 size; out vec2 uv; void main(){ vec2 c=vec2(gl_VertexID&1,gl_VertexID>>1); vec3 p=matrix*vec3(c*size,1.); gl_Position=vec4(p.xy,0.,1.); uv=c; }';

  var FX = NOISE + '\n' + [
    'uniform sampler2D t; uniform int mode; uniform float size; uniform float force; uniform float angle; uniform vec4 color; uniform vec4 second; out vec4 o;',
    'const float PI=3.14159265;',
    'vec4 S(vec2 p){ return texture(t,p/vec2(textureSize(t,0))); }',
    'vec3 onWhite(vec4 c){ return c.rgb+(1.-c.a); }',
    'vec4 around(vec2 p,float r,int n){ vec4 c=S(p); for(int i=0;i<n;i++){ float w=float(i)*2.39996,d=r*sqrt((float(i)+.5)/float(n)); c+=S(p+vec2(cos(w),sin(w))*d); } return c/float(n+1); }',
    'float plate(vec2 p,float cell,float ang,int which){ float k=cos(ang),n=sin(ang); vec2 q=vec2(p.x*k+p.y*n,p.y*k-p.x*n)/cell,i=floor(q)+.5,c=vec2(i.x*k-i.y*n,i.x*n+i.y*k)*cell; vec4 s=around(c,cell*.4,6); vec3 v=s.a>.004?s.rgb/s.a:vec3(1);',
    ' float black=1.-max(v.r,max(v.g,v.b)),one=which==0?v.r:which==1?v.g:v.b,ink=which==3?black:(1.-one-black)/max(1.-black,.001),r=sqrt(clamp(ink,0.,1.))*.72,e=min(.7/cell,.3); return r<.03?0.:1.-smoothstep(r-e,r+e,length(q-i)); }',
    'void main(){ vec2 p=gl_FragCoord.xy; vec4 c=texelFetch(t,ivec2(p),0),r=c; vec3 v=c.a>0.?c.rgb/c.a:vec3(0); const vec3 L=vec3(.299,.587,.114);',
    ' if(mode==0){ vec2 m=(floor(p/size)+.5)*size; vec4 s=vec4(0); for(int y=0;y<4;y++) for(int x=0;x<4;x++) s+=S(m+(vec2(x,y)-1.5)*size*.25); r=mix(c,s/16.,force); }',
    ' else if(mode==1){ vec3 w=mix(vec3(1),vec3(0.,.62,.89),plate(p,size,.262,0)); w*=mix(vec3(1),vec3(.9,.05,.5),plate(p,size,1.309,1)); w*=mix(vec3(1),vec3(1.,.9,.05),plate(p,size,0.,2)); w*=mix(vec3(1),vec3(.09),plate(p,size,.785,3)); r=vec4(mix(v,w,force)*c.a,c.a); }',
    ' else if(mode==2){ float g=noise(p/size)*.6+hash(floor(p/max(1.,size*.5))*.731)*.4-.5; r=vec4(clamp(v+g*force*.7,0.,1.)*c.a,c.a); }',
    ' else if(mode==3){ float n=max(1.,size); vec3 s=v*n; r=vec4(clamp(mix(v,(floor(s)+smoothstep(.42,.58,fract(s)))/n,force),0.,1.)*c.a,c.a); }',
    ' else if(mode==4){ float l=dot(v,L); r=vec4(mix(v,mix(color.rgb,second.rgb,smoothstep(.04,.96,l)),force)*c.a,c.a); }',
    ' else if(mode==5){ vec2 d=vec2(cos(angle),sin(angle))*size; vec4 a=S(p+d),b=S(p-d); r=mix(c,vec4(a.r,c.g,b.b,max(a.a,max(c.a,b.a))),force); }',
    ' else if(mode==6){ vec4 s=vec4(0); float all=0.; for(int k=0;k<8;k++){ float w=float(k)*PI/4.; vec4 m=vec4(0); vec3 u=vec3(0); float n=0.; for(int i=1;i<=4;i++) for(int j=-1;j<=1;j++){ float a=w+float(j)*.3,d=size*float(i)*.25; vec4 x=S(p+vec2(cos(a),sin(a))*d); m+=x; u+=x.rgb*x.rgb; n++; } m/=n; vec3 z=abs(u/n-m.rgb*m.rgb); float g=1./(1.+pow((z.r+z.g+z.b)*900.,4.)); s+=m*g; all+=g; } r=mix(c,s/max(all,1e-6),force); }',
    ' else if(mode==7){ float l=dot(onWhite(c),L),m=dot(onWhite(around(p,size,24)),L),a=clamp((m-l-.012)*(3.+force*26.),0.,1.); r=vec4(color.rgb*a,a); }',
    ' else if(mode==8){ vec3 s=onWhite(c); float l=dot(s,L),top=.02; for(int i=0;i<32;i++){ float w=float(i)*2.39996,d=size*sqrt((float(i)+.5)/32.); top=max(top,dot(onWhite(S(p+vec2(cos(w),sin(w))*d)),L)); } float x=1.-l/top,a=smoothstep(.34-force*.3,.62-force*.36,x); r=vec4(clamp(s/top*(1.-a*.35),0.,1.)*a,a); }',
    // 9 한 방향으로 흔들림, 10 가운데에서 퍼짐
    ' else if(mode==9||mode==10){ vec2 z=vec2(textureSize(t,0)),d=mode==9?vec2(cos(angle),sin(angle))*size:(p-z*.5)*size*.004; vec4 s=vec4(0); float j=hash(p*.37)-.5; for(int i=0;i<64;i++){ s+=S(p+d*((float(i)+.5+j)/32.-1.)); } r=mix(c,s/64.,force); }',
    ' r=clamp(r,0.,1.); r.rgb=min(r.rgb,vec3(r.a)); o=r; }'
  ].join('\n');

  AB.shaders = {
    dab: [DAB_VS, HEAD + PRINTED + '\nlayout(location=0) out vec4 o; void main(){ float a=printed(); o=vec4(a,0.,0.,a); }'],
    dabInk: [DAB_VS, HEAD + PRINTED + '\nlayout(location=0) out vec4 o; void main(){ float a=printed(); o=vec4(tint*a,a); }'],
    layer: [FULL_VS, HEAD + PAINTED + '\nout vec4 o; void main(){ o=sheet(ivec2(gl_FragCoord.xy)); }'],
    layerBlend: [FULL_VS, HEAD + PAINTED + '\n' + BLEND + '\nuniform sampler2D below; uniform int mode; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec4 s=sheet(p),d=texelFetch(below,p,0); if(s.a<=0.){ o=d; return; } vec3 cs=s.rgb/s.a,cb=d.a>0.?d.rgb/d.a:vec3(0); o=vec4(s.rgb*(1.-d.a)+d.rgb*(1.-s.a)+s.a*d.a*clamp(blend(cb,clamp(cs,0.,1.),mode),0.,1.),s.a+d.a*(1.-s.a)); }'],
    // 통과 폴더: 폴더를 쌓기 전(base)과 쌓은 뒤(layer)의 사이
    through: [FULL_VS, HEAD + PAINTED + '\nout vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); float k=opacity; if((flags&128)!=0) k*=left(texelFetch(veil,p,0).a,drawn(p),256); o=mix(texelFetch(base,p,0),texelFetch(layer,p,0),k); }'],
    // 마스크 만들기: 고른 곳만 남기거나(1) 가린 곳을 뒤집는다(0)
    unveil: [FULL_VS, HEAD + 'uniform sampler2D t; uniform int flags; out vec4 o; void main(){ vec4 c=texelFetch(t,ivec2(gl_FragCoord.xy),0); o=vec4(0.,0.,0.,1.-((flags&1)!=0?c.r:c.a)); }'],
    // 획을 레이어에 굳힌다(색과 세기만 내고, 섞는 일은 칩의 블렌딩이 한다)
    stroke: [FULL_VS, HEAD + 'uniform sampler2D stroke; uniform sampler2D mask; uniform sampler2D inks; uniform int flags; uniform float strokeOpacity; uniform vec4 color; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); float a=texelFetch(stroke,p,0).r*strokeOpacity; if((flags&16)!=0) a*=texelFetch(mask,p,0).r; if(a<=0.) discard; vec3 k=color.rgb; if((flags&64)!=0){ vec4 i=texelFetch(inks,p,0); if(i.a>0.) k=min(i.rgb/i.a,1.); } o=vec4(k*a,a); }'],
    // 획을 굳히기 전에 깎는다: 지우개가 지나간 만큼 덜어 내거나(0), 고른 곳만 남긴다(1)
    nibble: [FULL_VS, HEAD + 'uniform sampler2D stroke; uniform float strokeOpacity; uniform int flags; out vec4 o; void main(){ float a=texelFetch(stroke,ivec2(gl_FragCoord.xy),0).r*strokeOpacity; if((flags&1)!=0) a=1.-a; o=vec4(a); }'],
    copy: [FULL_VS, HEAD + 'uniform sampler2D t; out vec4 o; void main(){ o=texelFetch(t,ivec2(gl_FragCoord.xy),0); }'],
    lift: [FULL_VS, HEAD + 'uniform sampler2D t; uniform sampler2D mask; uniform float keep; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); float a=texelFetch(mask,p,0).r; o=texelFetch(t,p,0)*mix(1.-a,a,keep); }'],
    masked: [FULL_VS, HEAD + 'uniform sampler2D old; uniform sampler2D fresh; uniform sampler2D mask; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); o=mix(texelFetch(old,p,0),texelFetch(fresh,p,0),texelFetch(mask,p,0).r); }'],
    fill: [FULL_VS, HEAD + 'uniform sampler2D t; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy),e=textureSize(t,0)-1; float s=0.; for(int y=-2;y<=2;y++) for(int x=-2;x<=2;x++){ float v=texelFetch(t,clamp(p+ivec2(x,y),ivec2(0),e),0).r,d=length(vec2(x,y)); s=max(s,v*clamp(2.1-d,0.,1.)); } o=vec4(s); }'],
    smudge: [FULL_VS, HEAD + 'uniform sampler2D from; uniform sampler2D mask; uniform vec2 at; uniform vec2 back; uniform float size; uniform float hardness; uniform float strength; uniform int flags; uniform vec4 room; out vec4 o; void main(){ vec2 c=gl_FragCoord.xy; ivec2 p=ivec2(c); vec4 old=texelFetch(from,p,0); float d=length(c-at)/(size*.5); if(d>=1.){ o=old; return; } float a=strength*(1.-smoothstep(min(hardness,.95),1.,d)); if((flags&1)!=0) a*=texelFetch(mask,p,0).r; vec2 q=clamp(c+back,room.xy+.5,room.zw-.5); vec4 n=texture(from,q/vec2(textureSize(from,0))); if((flags&2)!=0) n=old.a>0.?vec4(n.a>0.?n.rgb/n.a*old.a:old.rgb,old.a):old; o=mix(old,n,a); }'],
    tune: [FULL_VS, HEAD + 'uniform sampler2D t; uniform sampler2D mask; uniform float hue; uniform float saturation; uniform float light; uniform float contrast; uniform float warmth; uniform int flags; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec4 s=texelFetch(t,p,0); if(s.a<=0.){ o=s; return; } vec3 c=s.rgb/s.a; float a=hue*6.2831853,k=cos(a),n=sin(a); vec3 y=vec3(dot(c,vec3(.299,.587,.114)),dot(c,vec3(.596,-.274,-.322)),dot(c,vec3(.211,-.523,.312))); y.yz=vec2(y.y*k-y.z*n,y.y*n+y.z*k)*(1.+saturation); c=vec3(dot(y,vec3(1.,.956,.621)),dot(y,vec3(1.,-.272,-.647)),dot(y,vec3(1.,-1.106,1.703))); c=light>=0.?c+(1.-c)*light:c*(1.+light); c=(c-.5)*(contrast>=0.?1.+contrast*2.:1.+contrast*.9)+.5; c+=vec3(.16,.03,-.16)*warmth; vec4 r=vec4(clamp(c,0.,1.)*s.a,s.a); o=(flags&1)!=0?mix(s,r,texelFetch(mask,p,0).r):r; }'],
    ramp: [FULL_VS, HEAD + NOISE + '\nuniform sampler2D t; uniform sampler2D mask; uniform vec2 a; uniform vec2 b; uniform vec4 first; uniform vec4 second; uniform int flags; out vec4 o; void main(){ ivec2 p=ivec2(gl_FragCoord.xy); vec2 c=gl_FragCoord.xy,d=b-a; float u=clamp((flags&1)!=0?length(c-a)/max(length(d),1e-3):dot(c-a,d)/max(dot(d,d),1e-3),0.,1.); vec4 g=mix(first,second,u),s=texelFetch(t,p,0); g.rgb=clamp(g.rgb+(hash(c*.37)-.5)/255.*g.a,vec3(0),vec3(g.a)); if((flags&8)!=0){ o=(flags&4)!=0?mix(s,g,texelFetch(mask,p,0).r):g; return; } if((flags&4)!=0) g*=texelFetch(mask,p,0).r; o=(flags&2)!=0?vec4(g.rgb*s.a+s.rgb*(1.-g.a),s.a):g+s*(1.-g.a); }'],
    // 밀어서 모양 바꾸기: 칸마다 색을 어디서 가져올지 적어 둔 지도를 고친다
    bend: [FULL_VS, HEAD + 'uniform sampler2D old; uniform vec2 at; uniform vec2 push; uniform vec2 canvas; uniform float size; uniform float strength; uniform int mode; out vec4 o; void main(){ vec2 p=gl_FragCoord.xy/vec2(textureSize(old,0))*canvas,c=p-at,f=texture(old,p/canvas).xy,m=vec2(0); float d=length(c)/(size*.5); if(d>=1.){ o=vec4(f,0.,0.); return; } float k=(1.-smoothstep(0.,1.,d))*strength; if(mode==0) m=-push*k; else if(mode==1) m=-c*k; else if(mode==2) m=c*k; else if(mode==3||mode==4){ float a=mode==3?-k:k,n=sin(a),e=cos(a); m=vec2(c.x*e-c.y*n,c.x*n+c.y*e)-c; } else { o=vec4(f*(1.-k),0.,0.); return; } o=vec4(texture(old,(p+m)/canvas).xy+m,0.,0.); }'],
    bent: [FULL_VS, HEAD + [
      'uniform sampler2D t; uniform sampler2D field; uniform sampler2D mask; uniform int flags; out vec4 o; vec4 T(vec2 p){ return texture(t,p/vec2(textureSize(t,0))); }',
      'vec4 sharp(vec2 p){ vec2 c=floor(p-.5)+.5,f=p-c,w0=f*(-.5+f*(1.-.5*f)),w1=1.+f*f*(-2.5+1.5*f),w2=f*(.5+f*(2.-1.5*f)),w3=f*f*(-.5+.5*f),w=w1+w2,a=c-1.,b=c+w2/w,d=c+2.;',
      ' vec4 r=(T(vec2(a.x,a.y))*w0.x+T(vec2(b.x,a.y))*w.x+T(vec2(d.x,a.y))*w3.x)*w0.y+(T(vec2(a.x,b.y))*w0.x+T(vec2(b.x,b.y))*w.x+T(vec2(d.x,b.y))*w3.x)*w.y+(T(vec2(a.x,d.y))*w0.x+T(vec2(b.x,d.y))*w.x+T(vec2(d.x,d.y))*w3.x)*w3.y; r.a=clamp(r.a,0.,1.); r.rgb=clamp(r.rgb,vec3(0),vec3(r.a)); return r; }',
      'void main(){ vec2 c=gl_FragCoord.xy; ivec2 p=ivec2(c); vec2 f=texture(field,c/vec2(textureSize(t,0))).xy; vec4 v=texelFetch(t,p,0); if(any(greaterThan(abs(f),vec2(.02)))){ vec4 n=sharp(c+f); v=(flags&1)!=0?mix(v,n,texelFetch(mask,p,0).r):n; } o=v; }'].join('\n')],
    fx: [FULL_VS, HEAD + FX],
    blur: [FULL_VS, HEAD + 'uniform sampler2D t; uniform vec2 way; uniform float sigma; out vec4 o; void main(){ vec2 z=vec2(textureSize(t,0)),p=gl_FragCoord.xy; vec4 s=texture(t,p/z); float all=1.; int n=int(ceil(sigma*2.8)); for(int i=1;i<=n&&i<=40;i++){ float x=float(i),w=exp(-x*x/(2.*sigma*sigma)); s+=w*(texture(t,(p+way*x)/z)+texture(t,(p-way*x)/z)); all+=2.*w; } o=s/all; }'],
    grow: [FULL_VS, HEAD + 'uniform sampler2D t; uniform float r; out vec4 o; void main(){ vec2 z=vec2(textureSize(t,0)),p=gl_FragCoord.xy; float a=texture(t,p/z).a; for(int i=0;i<32;i++){ float w=float(i)*.19634954; a=max(a,texture(t,(p+vec2(cos(w),sin(w))*r)/z).a); if((i&1)==0) a=max(a,texture(t,(p+vec2(cos(w),sin(w))*r*.5)/z).a); } o=vec4(a); }'],
    // 빛 · 그림자 · 테두리: 흐리거나 넓힌 그림(soft)과 원래 그림을 합친다
    join: [FULL_VS, HEAD + 'uniform sampler2D t; uniform sampler2D soft; uniform int mode; uniform float force; uniform vec2 shift; uniform vec4 color; out vec4 o; void main(){ vec2 p=gl_FragCoord.xy,z=vec2(textureSize(t,0)); vec4 c=texelFetch(t,ivec2(p),0); if(mode==0){ vec4 g=texture(soft,p/z)*min(force*1.6,1.6); g=min(g,vec4(1)); o=vec4(g.rgb+c.rgb-g.rgb*c.rgb,g.a+c.a-g.a*c.a); o.rgb=min(o.rgb,vec3(o.a)); return; } vec2 q=(p-shift)/z; float a=(q.x<0.||q.y<0.||q.x>1.||q.y>1.)?0.:texture(soft,q).a*force; if(mode==2) a=texture(soft,p/z).a*force; o=c+vec4(color.rgb*a,a)*(1.-c.a); }'],
    sharpen: [FULL_VS, HEAD + 'uniform sampler2D t; uniform sampler2D soft; uniform float force; out vec4 o; void main(){ vec2 z=vec2(textureSize(t,0)); vec4 c=texelFetch(t,ivec2(gl_FragCoord.xy),0),b=texture(soft,gl_FragCoord.xy/z); o=c+(c-b)*force; o.a=c.a; o.rgb=clamp(o.rgb,vec3(0),vec3(o.a)); }'],
    quad: [QUAD_VS, HEAD + UNDER + '\nin vec2 uv; uniform sampler2D t; out vec4 o; void main(){ o=under(t,uv,8); }'],
    show: [QUAD_VS, HEAD + UNDER + '\n' + [
      'in vec2 uv; uniform sampler2D t; uniform sampler2D mask; uniform float scale; uniform float time; uniform int flags; uniform vec2 size; uniform vec4 dark; uniform vec4 bright; out vec4 o;',
      'float M(vec2 q){ return (q.x<0.||q.y<0.||q.x>1.||q.y>1.)?0.:texture(mask,q).r; }',
      'void main(){ vec4 c=scale>3.?texelFetch(t,ivec2(uv*size),0):under(t,uv,4); vec2 g=floor(gl_FragCoord.xy/16.); c+=mix(dark,bright,mod(g.x+g.y,2.))*(1.-c.a);',
      ' if((flags&1)!=0){ vec2 px=1.2/(size*scale); float m=M(uv),x=M(uv+vec2(px.x,0.)),y=M(uv+vec2(0.,px.y)); bool i=m>.5; if(i!=(x>.5)||i!=(y>.5)){ float d=fract((gl_FragCoord.x-gl_FragCoord.y)/12.-time); c=vec4(vec3(d<.5?.05:1.),1.); } else if(!i) c.rgb=mix(c.rgb,vec3(.5),.16); }',
      ' if((flags&2)!=0) c.rgb=vec3(dot(c.rgb,vec3(.299,.587,.114))); o=vec4(c.rgb,1.); }'].join('\n')]
  };
})();

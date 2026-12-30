/* ABCHICKEND DRAWING 웹판 - 입체 배경을 만화처럼 그린다(WebGL2).
   1. 무엇이 어디에 보이는지  2. 물건의 가장자리 선  3. 빛과 색. 큰 그림은 조각으로 나누어 그린다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, R = AB.R;

  // ---------------------------------------------------------------- 셰이더
  var HEAD = '#version 300 es\nprecision highp float; precision highp int; precision highp sampler2D; precision highp usampler2D; precision highp sampler2DShadow;\n';
  var STAGE = [
    'uniform mat4 see,sun,top; uniform vec4 eye,right,up,front,beam,orb,light,shade,zenith,horizon,haze,ink; uniform vec2 full,from;',
    'uniform float line,wobble,hour,clouds,grain,dots,season,weather; uniform int fine,bulbs,flags,style;',
    'const int kPlain=0,kSign=1,kPane=2,kLamp=3,kLeaf=4,kBrick=5,kTile=6,kBoard=7,kGround=8,kShine=9,kScreen=10,kGrass=11,kWater=12,kWire=13,kCloth=14,kPaint=15,kRibs=16,kBooks=17,kGoods=18,kStone=19,kFar=20,kGlaze=21,kBlade=22,kNeedle=23,kBloom=24,kSand=25,kRock=26,kSea=27,kFall=28,kBark=29,kTurf=30,kMoor=31,kShade=32;',
    'const int sNoSky=1,sNoShadow=2,sInside=4,sOut=8,sWhite=16,sBare=32,sSpace=64,sFromAbove=128;',
    'bool soft(int k){ return k==kLeaf||k==kBlade||k==kNeedle||k==kBloom; }',
    'bool on(int f){ return (flags&f)!=0; }',
    'vec3 orbly(){ return orb.w<1.5?vec3(1.,.97,.86):vec3(1.,.93,.7); }',
    'float glitter(vec3 r){ if(orb.w<.5) return 0.; vec2 a=r.xz,b=orb.xz; float d=dot(a,b)/max(1e-4,length(a)*length(b)); return pow(max(0.,d),orb.w<1.5?260.:130.)*.92; }',
    'float dice(vec2 p){ vec3 q=fract(vec3(p.x,p.y,p.x)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }',
    'float mist(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f); return mix(mix(dice(i),dice(i+vec2(1,0)),f.x),mix(dice(i+vec2(0,1)),dice(i+1.),f.x),f.y); }',
    'float fog3(vec2 p){ return mist(p)*.5+mist(p*2.03+7.1)*.27+mist(p*4.1+3.7)*.15+mist(p*8.3+1.3)*.08; }',
    // 값과 함께 기울기도 준다(x 값, yz 기울기): 선의 굵기를 갈림길 안에서 미분하지 않고 안다
    'vec3 mistd(vec2 p){ vec2 i=floor(p),f=fract(p),u=f*f*(3.-2.*f),du=6.*f*(1.-f); float a=dice(i),b=dice(i+vec2(1,0)),c=dice(i+vec2(0,1)),d=dice(i+1.); return vec3(mix(mix(a,b,u.x),mix(c,d,u.x),u.y),du.x*mix(b-a,d-c,u.y),du.y*mix(c-a,d-b,u.x)); }',
    'vec3 fog3d(vec2 p){ vec3 a=mistd(p),b=mistd(p*2.03+7.1),c=mistd(p*4.1+3.7),d=mistd(p*8.3+1.3); return vec3(a.x*.5+b.x*.27+c.x*.15+d.x*.08,a.yz*.5+b.yz*(.27*2.03)+c.yz*(.15*4.1)+d.yz*(.08*8.3)); }',
    'float twig(vec2 u,float r){ float d=1.; for(int i=0;i<7;i++){ float w=float(i)/7.*6.2832+r*6.,k=.42+.16*fract(r*13.7+float(i)*.37); vec2 c=vec2(cos(w),sin(w))*.48,q=u-c; float a=w+.5*sin(r*40.+float(i)*2.1); q=vec2(q.x*cos(a)+q.y*sin(a),-q.x*sin(a)+q.y*cos(a)); d=min(d,length(q/vec2(k,k*.42))-1.); } return d; }',
    'float needles(vec2 u,float r){ u.x+=.12*sin(u.y*3.+r*9.); float y=u.y*5.2+r*5.,side=abs(u.x),k=fract(y-side*1.7),reach=.86*(1.-.42*u.y)*(.72+.28*fract(floor(y-side*1.7)*.618+r)); float d=max(side-reach,abs(k-.5)-.36*(1.12-side/max(reach,.01))); return max(min(d,side-.07),abs(u.y)-.96); }',
    'float petals(vec2 u,float r){ float l=length(u),w=(l>0.?atan(u.y,u.x):0.)+r*6.3,n=r>.6?8.:5.,a=abs(fract(w/6.2832*n)-.5)*2.; return l-(.52+.44*sqrt(max(0.,1.-a*a))); }',
    'vec3 ray(vec2 p){ vec2 u=(p+from)/full*2.-1.; return front.xyz+right.xyz*u.x-up.xyz*u.y; }',
    'float cloudy(float d){ return 1.-exp(-max(0.,d-6.)*haze.w); }',
    'vec4 packWay(vec3 n,float g){ return (vec4(n,g)*127.+128.)/255.; }',
    'vec4 openWay(vec4 v){ return (floor(v*255.+.5)-128.)/127.; }'
  ].join('\n') + '\n';
  var CORNER = 'layout(location=0) in vec3 at; layout(location=1) in vec4 dir; layout(location=2) in vec2 uvs; layout(location=3) in vec4 tint; layout(location=4) in uint mark;\n';

  var PLACE_VS = CORNER + [
    'out vec3 vAt; out vec3 vOut; out vec2 vUv; flat out vec4 vColor; flat out uint vId;',
    'void main(){ vec3 p=at; if((mark&255u)==13u){ float far=max(.1,dot(p-eye.xyz,front.xyz)),least=far*eye.w*.75; p+=dir.xyz*max(0.,least-uvs.x); }',
    ' gl_Position=see*vec4(p,1.); gl_Position.y=-gl_Position.y;',
    '#ifndef CLIP\n gl_Position.z=gl_Position.w-.12;\n#endif',
    ' vAt=p; vOut=dir.xyz; vUv=uvs; vColor=tint; vId=mark; }'
  ].join('\n');

  var PLACE_FS = [
    'in vec3 vAt; in vec3 vOut; in vec2 vUv; flat in vec4 vColor; flat in uint vId; uniform sampler2D signs;',
    'layout(location=0) out vec4 oPaint; layout(location=1) out vec4 oWay; layout(location=2) out uvec2 oFar;',
    // 무늬의 선이 여기서 얼마나 진한지. v는 무늬를 세는 수, f는 한 점마다 v가 바뀌는 크기
    'float ruled(float v,float f,float w){ f=max(f,1e-6); return (1.-smoothstep(w-.5,w+.5,abs(fract(v-.5)-.5)/f))*(1.-smoothstep(.07,.24,f)); }',
    'vec3 lively(vec3 c,float k){ return clamp(c*(1.+k),0.,1.); }',
    'vec3 packet(float h){ int i=min(9,int(h*10.)); return i==0?vec3(.86,.33,.29):i==1?vec3(.95,.72,.3):i==2?vec3(.3,.55,.72):i==3?vec3(.36,.62,.45):i==4?vec3(.93,.9,.82):i==5?vec3(.55,.4,.62):i==6?vec3(.9,.55,.4):i==7?vec3(.25,.34,.5):i==8?vec3(.75,.82,.86):vec3(.62,.42,.3); }',
    'float grassy(inout vec3 c,vec3 at,float fx){',
    ' c=season<.5?mix(c,vec3(.68,.84,.42),.4):season>2.5?mix(c,vec3(.74,.7,.52),.62):season>1.5?mix(c,vec3(.83,.71,.36),.52):c; float v=mist(at.xz*.9)*.55+mist(at.xz*4.3)*.45; c=lively(c,v>.58?.09:v<.4?-.1:0.);',
    ' vec2 q=at.xz*vec2(9.,3.4); float k=dice(floor(q)); vec2 f=fract(q); float f1=fx*9.; return k>.86&&abs(f.x-.5-(f.y-.5)*.25)<max(.06,f1*.8)&&f.y>.2&&f.y<.8?.45*(1.-smoothstep(.1,.35,f1)):0.; }',
    'vec2 side(vec3 p,vec3 a){ return a.y>.72?p.xz:a.x>a.z?p.zy:p.xy; }',
    'float rocky(inout vec3 c,vec3 at,vec3 n,float z,float w,vec3 dx,vec3 dy){',
    ' vec3 a=abs(n); float s=exp2(-floor(log2(max(z,6.)/6.))); vec2 p=side(at,a)*s,px=side(dx,a)*s,py=side(dy,a)*s; float v=fog3(p*.9+3.1); vec3 t=fog3d(vec2(p.x*.55+p.y*.25,p.y*2.3)+11.),u=fog3d(vec2(p.x*1.9,p.y*.5)+23.);',
    ' vec2 gt=vec2(t.y*.55,t.y*.25+t.z*2.3)*3.1,gu=vec2(u.y*1.9,u.z*.5)*2.3; c=lively(c,v>.56?.05:v<.42?-.07:0.); c=lively(c,t.x>.6?.03:t.x<.4?-.05:0.); if(a.y<.5&&u.x>.6) c*=.93;',
    ' float g=abs(fract(t.x*3.1)-.5),e=max(abs(dot(gt,px))+abs(dot(gt,py)),1e-5),h=abs(fract(u.x*2.3)-.5),j=max(abs(dot(gu,px))+abs(dot(gu,py)),1e-5);',
    ' return max(v>.46?(1.-smoothstep(w-.5,w+.5,g/e))*(1.-smoothstep(.12,.4,e)):0.,a.y<.5&&v<.55?(1.-smoothstep(w-.5,w+.5,h/j))*(1.-smoothstep(.12,.4,j))*.8:0.)*.7; }',
    'void main(){',
    ' vec3 dx=dFdx(vAt),dy=dFdy(vAt); vec2 ux=dFdx(vUv),uy=dFdy(vUv),fu=abs(ux)+abs(uy); vec3 fa=abs(dx)+abs(dy);',
    ' vec3 c=vColor.rgb,n=normalize(vOut),to=eye.xyz-vAt; int kind=int(vId&255u); if(!soft(kind)){ vec3 g=cross(dx,dy); if(dot(g,to)<0.) g=-g; if(dot(n,g)<0.) n=-n; }',
    ' float rule=0.,glow=0.,extra=vColor.a,w=line*.3; vec2 u=vUv; bool night=hour>1.5,dusk=hour>.5;',
    ' if(kind==kSign){ c=textureGrad(signs,u,ux,uy).rgb; if(extra>.5) glow=night?.92:dusk?.35:0.; }',
    ' else if(kind==kPane){ vec3 r=reflect(-normalize(to),n); float h=dice(vec2(extra*251.,3.7)),hi=clamp(r.y*.9+.35+(u.y-.5)*.25,0.,1.); vec3 sky=mix(horizon.rgb,zenith.rgb,hi)*.82; c=mix(c,sky,.62);',
    '  float b=u.x*.9+u.y*.55+h; b=fract(b*.8); c=mix(c,vec3(1),(b>.42&&b<.56)||(b>.6&&b<.64)?.22:0.);',
    '  if(h>.45){ float s=.16+.24*fract(h*17.); if(u.x<s||u.x>1.-s) c=mix(c,vec3(.94,.92,.87),.55); } else if(h>.25&&u.y>.45+h) c=mix(c,vec3(.9,.89,.85),.6);',
    '  if(night&&fract(h*7.3)>.45){ vec3 l=fract(h*31.)>.3?vec3(1.,.84,.55):vec3(.85,.93,1.); c=l*(.82+.2*u.y); if(u.x<.2||u.x>.8) c*=.86; glow=.95; } else if(night) c*=.75; }',
    ' else if(kind==kLamp) glow=on(sInside)?(night?(on(sOut)?0.:1.):.5):night?1.:dusk?.8:.25;',
    ' else if(kind==kLeaf){ float d=twig(u,extra); if(d>0.) discard; float r=fract(extra*7.7); c=lively(c,(r-.5)*.16); rule=r>.72&&d>-.16?.55*(1.-smoothstep(.02,.09,max(fu.x,fu.y)*3.)):0.; }',
    ' else if(kind==kBrick){ float row=floor(u.y); vec2 q=vec2(u.x+(mod(row,2.)<.5?0.:.5),u.y); rule=max(ruled(q.y,fu.y,w),ruled(q.x,fu.x,w))*.8; float k=dice(vec2(floor(q.x),row)); c=lively(c,(k-.5)*.17*(1.-smoothstep(.2,.6,fu.y))); }',
    ' else if(kind==kTile){ rule=max(ruled(u.x,fu.x,w),ruled(u.y,fu.y,w))*.75; float k=dice(floor(u)); c=lively(c,(k-.5)*.07*(1.-smoothstep(.2,.6,max(fu.x,fu.y)))); }',
    ' else if(kind==kBoard){ float row=floor(u.y),x=u.x+dice(vec2(row,4.2)); rule=max(ruled(u.y,fu.y,w),ruled(x,fu.x,w))*.8; float k=dice(vec2(floor(x),row)); c=lively(c,(k-.5)*.2*(1.-smoothstep(.3,.8,fu.y))); float v=mist(vec2(x*3.+k*40.,u.y*7.+k*9.)); if(v>.62) c*=.965; }',
    ' else if(kind==kGround){ float v=mist(vAt.xz*1.7)*.6+mist(vAt.xz*7.)*.4; c=lively(c,v>.56?.035:v<.4?-.03:0.); float d=dice(floor(vAt.xz*28.)); if(d>.985&&fa.x<.02) c*=.9; }',
    ' else if(kind==kShine){ float b=fract(u.x*.8+u.y*.6+extra); if(!((b>.4&&b<.52)||(b>.56&&b<.585))) discard; c=night?vec3(.75,.82,.95):vec3(1); if(((int(gl_FragCoord.x)+int(gl_FragCoord.y))&1)==0) discard; }',
    ' else if(kind==kScreen){ c=mix(c,vec3(.75,.9,1),.25+.3*u.y); float b=fract(u.x*.8+u.y*.5); if(b>.55&&b<.72) c=mix(c,vec3(1),.16); glow=night?.9:.55; }',
    ' else if(kind==kGrass) rule=grassy(c,vAt,fa.x);',
    ' else if(kind==kTurf){ float v=fog3(vAt.xz*.42+vAt.y*.2); if(n.y+(v-.5)*.5<.745){ c=vec3(.71,.665,.585); rule=rocky(c,vAt,n,length(to),w,dx,dy); } else rule=grassy(c,vAt,fa.x); }',
    ' else if(kind==kMoor){ float v=fog3(vAt.xz*.6); if(v>.575){ c=vec3(.66,.56,.39); float k=mist(vAt.xz*3.1); c=lively(c,k>.6?.06:k<.35?-.06:0.); } else rule=grassy(c,vAt,fa.x); }',
    ' else if(kind==kWater){ float v=mist(vec2(vAt.x*.5,vAt.z*2.6)); vec3 r=mix(horizon.rgb,zenith.rgb,.5); c=mix(c,r,.4); if(v>.68) c=mix(c,vec3(1),.45); else if(v<.3) c*=.93; float g=glitter(reflect(-normalize(to),n))*smoothstep(.56,.6,v); c=mix(c,orbly(),g); glow=g; }',
    ' else if(kind==kCloth){ float i=u.x*43.9824+sin(u.y*3.+u.x*9.)*.7,f=sin(i),k=cos(u.y*3.+u.x*9.)*.7; vec2 g=cos(i)*vec2(43.9824+9.*k,3.*k); float e=abs(dot(g,ux))+abs(dot(g,uy)); c*=f<-.35?.88:1.; rule=.5*(1.-smoothstep(0.,1.4,abs(f+.9)/max(e,1e-4)))*(u.y>.05?1.:0.); }',
    ' else if(kind==kPaint){ float v=mist(vAt.xz*9.)*.6+mist(vAt.xz*31.)*.4; if(v>.74) discard; }',
    ' else if(kind==kRibs){ rule=ruled(u.y,fu.y,w)*.7; c*=fract(u.y)<.22?.93:1.; }',
    ' else if(kind==kBooks){ float i=floor(u.x),h=.66+.3*dice(vec2(i,1.+extra*91.)); if(u.y>h) c*=.45; else { c=mix(packet(dice(vec2(i,5.+extra*57.))),vec3(.6),.12); float x=fract(u.x); if((u.y>h*.72&&u.y<h*.8)||(u.y>h*.16&&u.y<h*.2)) c=mix(c,vec3(.97,.94,.84),.75); if(x<.14) c*=.86; rule=max(ruled(u.x,fu.x,w),(1.-smoothstep(w-.5,w+.5,(h-u.y)/max(fu.y,1e-5)))*(1.-smoothstep(.05,.2,fu.x)))*.8; } }',
    ' else if(kind==kGoods){ float row=floor(u.y),group=floor(u.x/3.),t=dice(vec2(group,row+extra*77.)),h=.62+.26*t; vec2 f=fract(u); if(f.y>h) c*=.55; else { vec3 a=packet(t),b=packet(fract(t*9.7)); c=f.y>h*.3&&f.y<h*.66?mix(b,vec3(1),.45):a; if(f.x<.1) c*=.86; rule=max(ruled(u.x,fu.x,w),(1.-smoothstep(w-.5,w+.5,(h-f.y)/max(fu.y,1e-5)))*(1.-smoothstep(.05,.2,fu.x)))*.75; } rule=max(rule,ruled(u.y,fu.y,w)); }',
    ' else if(kind==kStone){ float v=fog3(u*1.6+extra*9.),k=abs(fract(v*3.2)-.5); c=lively(c,k<.045?-.09:v>.55?.03:0.); }',
    ' else if(kind==kFar){ float k=dice(floor(u)+extra*40.); vec2 f=fract(u); if(f.x>.22&&f.x<.78&&f.y>.25&&f.y<.8&&fu.x<.45){ c=lively(c,-.12-.1*k); if(night&&k>.6){ c=vec3(1.,.84,.56); glow=.8; } } }',
    ' else if(kind==kGlaze){ vec3 r=reflect(-normalize(to),n); c=mix(c,mix(horizon.rgb,zenith.rgb,clamp(r.y*1.2+.2,0.,1.)),night?.25:.42)*.8; float b=fract(u.x*.9+u.y*.6+extra); if(b>.5&&b<.62) c=mix(c,vec3(1),.2); }',
    ' else if(kind==kBlade) c=lively(c,(extra-.5)*.3);',
    ' else if(kind==kNeedle){ float d=needles(u,extra); if(d>0.) discard; c=lively(c,(fract(extra*7.7)-.5)*.2+(u.y>.35?.08:0.)); }',
    ' else if(kind==kBloom){ float d=petals(u,extra); if(d>0.) discard; float l=length(u); if(l<.24) c=mix(vec3(.98,.8,.28),vec3(.55,.36,.2),extra>.8?1.:0.); else if(l<.5) c*=.93; rule=d>-.1||abs(l-.24)<.05?.5*(1.-smoothstep(.05,.14,length(fu))):0.; }',
    ' else if(kind==kSand){ float v=mist(vAt.xz*.7)*.6+mist(vAt.xz*2.9)*.4; c=lively(c,v>.6?.05:v<.38?-.05:0.); vec3 m=mistd(vAt.xz*.8); vec2 g=vec2(m.y*4.,5.2+m.z*4.); float f1=fa.z*5.2,r=vAt.z*5.2+m.x*5.,e=abs(dot(g,dx.xz))+abs(dot(g,dy.xz)); rule=mist(vAt.xz*.5+9.)>.56?ruled(r,e,w)*.4*(1.-smoothstep(.05,.2,f1)):0.; if(dice(floor(vAt.xz*34.))>.985&&fa.x<.016) c*=.82; }',
    ' else if(kind==kRock) rule=rocky(c,vAt,n,length(to),w,dx,dy);',
    ' else if(kind==kSea){ float z=length(to),o=log2(max(z,3.)/3.),i=floor(o),b=o-i; vec3 r=reflect(-normalize(to),n); float hi=clamp(r.y,0.,1.); c=mix(c,mix(horizon.rgb,zenith.rgb,.35+.5*hi),.25+.4*pow(1.-clamp(normalize(to).y,0.,1.),3.)); float t=0.,low=0.,pen=0.;',
    '  for(int j=0;j<2;j++){ float k=exp2(-(i+float(j))),h=j==0?1.-b:b; vec2 s=k*vec2(.55,1.5),p=vAt.xz*s+float(j)*4.7+i*1.3; vec3 m=mistd(p),q=mistd(p*vec2(2.1,2.4)+5.2); float v=m.x*.62+q.x*.38; vec2 g=(m.yz*.62+q.yz*vec2(2.1,2.4)*.38)*s; float e=abs(dot(g,dx.xz))+abs(dot(g,dy.xz)); t+=h*smoothstep(.64,.66,v); low+=h*(1.-smoothstep(.33,.35,v)); pen+=h*(1.-smoothstep(0.,1.,abs(v-.655)/max(e,1e-5)-w*.6)); }',
    '  c=mix(c,night?horizon.rgb*1.5:vec3(.96,.99,1),t*.6); c*=1.-.1*low; float shine=pow(max(0.,dot(normalize(r+vec3(0,.12,0)),beam.xyz)),26.)*beam.w; if(t>.45) c=mix(c,light.rgb,min(1.,shine*2.2)); float g=glitter(r)*smoothstep(.3,.5,t); c=mix(c,orbly(),g); glow=max(glow,g); rule=min(pen,1.)*.45; }',
    ' else if(kind==kFall){ vec3 m=mistd(vec2(u.x*5.,u.y*.55+extra*7.)),q=mistd(vec2(u.x*13.+3.,u.y*1.1)); float v=m.x*.6+q.x*.4; vec2 g=vec2(m.y*3.+q.y*5.2,m.z*.33+q.z*.44); float e=abs(dot(g,ux))+abs(dot(g,uy)); c=v>.55?vec3(.98,.995,1):v<.4?c*.86:c; rule=(1.-smoothstep(0.,1.,abs(v-.55)/max(e,1e-5)-w*.5))*.35; }',
    ' else if(kind==kBark){ vec3 m=mistd(vec2(u.x*9.,u.y*1.6)); vec2 g=vec2(9.+m.y*19.8,m.z*3.52); c=lively(c,m.x>.6?.08:m.x<.36?-.12:0.); rule=ruled(u.x*9.+m.x*2.2,abs(dot(g,ux))+abs(dot(g,uy)),w)*.35; }',
    '#ifndef CLIP\n gl_FragDepth=.06*gl_FragCoord.w;\n#endif',
    ' oPaint=vec4(c,clamp(rule,0.,1.)); oWay=packWay(n,glow); oFar=uvec2(floatBitsToUint(1./gl_FragCoord.w),vId); }'
  ].join('\n');

  // 그림자와 하늘에서 내려다본 지붕
  var CAST_VS = CORNER + 'out vec2 vUv; flat out int vKind; flat out float vExtra; void main(){ int k=int(mark&255u); vec4 p=(on(sFromAbove)?top:sun)*vec4(at,1.); p.z=clamp(p.z,0.,1.)*2.-1.; if(on(sFromAbove)&&soft(k)) p=vec4(2.,2.,2.,1.); gl_Position=p; vUv=uvs; vKind=k; vExtra=tint.a; }';
  var CAST_FS = 'in vec2 vUv; flat in int vKind; flat in float vExtra; void main(){ if(vKind==kShine||vKind==kShade||vKind==kWire||vKind==kSea||vKind==kWater) discard; if(vKind==kLeaf&&twig(vUv,vExtra)>0.) discard; if(vKind==kNeedle&&needles(vUv,vExtra)>0.) discard; if(vKind==kBloom&&petals(vUv,vExtra)>0.) discard; }';

  var WHOLE_VS = 'void main(){ gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0.,1.); }';
  // 점마다: 오른쪽·아래 점과의 사이에 선이 있는지, 얼마나 굵고 진한지
  var EDGE_FS = [
    'uniform sampler2D way; uniform usampler2D far; out vec4 o;',
    'void main(){ ivec2 q=ivec2(gl_FragCoord.xy),most=textureSize(way,0)-1; uvec2 fi=texelFetch(far,q,0).rg; int a=int(fi.g); if((a&255)==kShade) a=0; float fa=uintBitsToFloat(fi.r); vec3 na=openWay(texelFetch(way,q,0)).xyz,ra=ray(vec2(q)+.5),pa=ra*fa; float wide=0.,strong=0.;',
    ' for(int k=0;k<2;k++){ ivec2 z=min(q+(k==0?ivec2(1,0):ivec2(0,1)),most); uvec2 gi=texelFetch(far,z,0).rg; int b=int(gi.g); if((b&255)==kShade) b=0; if((a==0&&b==0)||(a&255)==kShine||(b&255)==kShine) continue; float fb=uintBitsToFloat(gi.r),w=0.;',
    '  if(a==0||b==0) w=1.25; else { vec3 nb=openWay(texelFetch(way,z,0)).xyz,pb=ray(vec2(z)+.5)*fb,d=pb-pa; float off=max(abs(dot(d,na)),abs(dot(d,nb))),near=min(fa,fb),slack=.012+near*.0025; bool leaf=soft(a&255)&&soft(b&255);',
    '   if((a>>10)!=(b>>10)){ if(((a|b)&256)!=0&&off<slack) w=0.; else w=off>.25+near*.02?1.25:.95; } else if(leaf) w=off>.9+near*.02?.6:0.; else if(dot(na,nb)<.8) w=.62; else if(off>slack*2.5) w=.85; }',
    '  float near=a==0?fb:b==0?fa:min(fa,fb);',
    '  if(w>0.){ int x=a&255,y=b&255; if(x==kBlade||y==kBlade||x==kBloom||y==kBloom) w*=.4*clamp(1.4-near*.05,0.,1.); else if(x==kNeedle||y==kNeedle) w*=.6; }',
    '  if(w>0.){ w*=line*float(fine)*.5*clamp(pow(4.5/max(near,.5),.42),.34,1.25); if(w>wide){ wide=w; strong=1.-.8*cloudy(near); } } }',
    ' o=vec4(min(wide/16.,1.),strong,0.,0.); }'
  ].join('\n');

  var JOIN_FS = [
    'uniform sampler2D color,way,edge; uniform usampler2D far; uniform sampler2DShadow map,above; uniform vec4 bulbAt[40],bulbColor[40]; uniform ivec4 r; layout(location=0) out vec4 oPaint; layout(location=1) out vec4 oLines;',
    'float sunlit(vec3 p,vec3 n){ vec4 q=sun*vec4(p+n*.025,1.); vec2 u=q.xy*.5+.5; if(any(lessThan(u,vec2(.002)))||any(greaterThan(u,vec2(.998)))) return 1.; float e=.6/float(textureSize(map,0).x),z=q.z-.0006,t=0.; t+=textureLod(map,vec3(u+vec2(-e,-e),z),0.); t+=textureLod(map,vec3(u+vec2(e,-e),z),0.); t+=textureLod(map,vec3(u+vec2(-e,e),z),0.); t+=textureLod(map,vec3(u+vec2(e,e),z),0.); return smoothstep(.3,.7,t*.25); }',
    'float open(vec3 p){ vec4 q=top*vec4(p+vec3(0,.09,0),1.); vec2 u=q.xy*.5+.5; if(any(lessThan(u,vec2(.002)))||any(greaterThan(u,vec2(.998)))||q.z<0.) return 1.; float e=1.2/float(textureSize(above,0).x),t=0.; t+=textureLod(above,vec3(u+vec2(-e,-e),q.z),0.); t+=textureLod(above,vec3(u+vec2(e,-e),q.z),0.); t+=textureLod(above,vec3(u+vec2(-e,e),q.z),0.); t+=textureLod(above,vec3(u+vec2(e,e),q.z),0.); return t*.25; }',
    'vec4 falling(vec2 p,vec3 d,float f,out float rim){',
    ' vec4 o=vec4(0); rim=0.; bool rain=weather<1.5,snow=weather<2.5; for(int j=5;j>=0;j--){',
    '  float z=1.5*pow(1.72,float(j)),away=float(j)/5.; if(f<z||open(eye.xyz+d*z-vec3(0,.22,0))<.5) continue; float a=0.,e=0.; vec3 c=vec3(1);',
    '  if(rain){ float w=.1+.02*sin(float(j)*2.1); vec2 q=vec2(p.x*cos(w)+p.y*sin(w),-p.x*sin(w)+p.y*cos(w)),n=vec2(74,640)/(1.+away*2.4); q/=n; float i=floor(q.x),h=dice(vec2(i,float(j)*7.3)); q.y+=h*9.; float k=floor(q.y),g=dice(vec2(i*1.7+float(j)*13.1,k)); if(g>.62) continue; vec2 v=fract(q); float len=.2+.7*dice(vec2(k,i+3.)),x=abs(v.x-.2-.6*h)*n.x,y=v.y/len; if(y>1.) continue; float wide=(2.1-1.2*away)*sin(y*3.1416); a=(1.-smoothstep(wide-.7,wide+.7,x))*(.62-.2*away); c=hour>1.5?vec3(.62,.7,.86):vec3(.94,.97,1); e=a*.75; }',
    '  else { float n=(snow?210.:330.)/(1.+away*3.2); vec2 q=p/n+vec2(float(j)*3.71,float(j)*1.93); vec2 i=floor(q),v=fract(q)-.5; float h=dice(i+float(j)*17.),g=dice(i*1.31+7.7+float(j)); if(h>(snow?.62:.3+.16*away)) continue; v-=(vec2(g,dice(i+41.3))-.5)*.62;',
    '   if(snow){ float s=.028+.062*g*g,l=length(v),x=1.2/n; a=(1.-smoothstep(s-x,s+x,l))*.95; e=(1.-smoothstep(0.,2.*x,abs(l-s)))*.8; c=hour>1.5?vec3(.86,.9,1):vec3(1); }',
    '   else { float w=g*6.2832,t=.35+.65*fract(h*53.); v=vec2(v.x*cos(w)+v.y*sin(w),-v.x*sin(w)+v.y*cos(w)); vec2 m=vec2(.13,.082*t); float y=v.x/m.x,k=length(v/m)+(y>.55?.35*(1.-smoothstep(0.,.35,abs(v.y/m.y)))*(y-.55)*2.:0.),x=1.4/(n*m.y); a=1.-smoothstep(1.-x,1.+x,k); e=(1.-smoothstep(0.,1.6*x,abs(k-1.)))*.8; vec3 l=season<.5?mix(vec3(.98,.8,.87),vec3(.95,.66,.77),g):season>1.5?(g>.6?vec3(.86,.38,.2):g>.3?vec3(.93,.66,.25):vec3(.78,.5,.24)):mix(vec3(.5,.72,.36),vec3(.66,.82,.42),g); c=l*mix(shade.rgb,light.rgb,.7*beam.w)*(abs(v.y)<.006?.86:1.); } }',
    '  o.rgb=mix(o.rgb,c,a); o.a=o.a+(1.-o.a)*a; rim=max(rim*(1.-a),e); } return o; }',
    'float heaps(vec2 p){ float v=mist(p)*.6,k=.24; for(int i=0;i<4;i++){ p=p*2.17+5.3; v+=abs(mist(p)*2.-1.)*k; k*=.52; } return v; }',
    'vec3 heaven(vec3 d){ d=normalize(d); float h=clamp(d.y,-.05,1.); vec3 c=mix(horizon.rgb,zenith.rgb,smoothstep(0.,.62,h));',
    ' if(hour>1.5||on(sSpace)){ vec2 g=d.xz/(abs(d.y)+.35)*46.; vec2 i=floor(g); float k=dice(i); vec2 p=fract(g)-.5-(vec2(dice(i+3.1),dice(i+8.7))-.5)*.6; if(k>.86&&(h>.04||on(sSpace))&&(weather<.5||weather>3.5)) c=mix(c,vec3(1,.98,.9),(1.-smoothstep(.03,.09*k,length(p)))*smoothstep(.05,.3,h)); }',
    ' else { float z=max(0.,dot(d,beam.xyz)); c=mix(c,light.rgb,.55*pow(z,90.)+.16*pow(z,7.)); }',
    ' if(orb.w>.5){ bool moon=orb.w<1.5; float size=moon?.046:.056,away=acos(clamp(dot(d,orb.xyz),-1.,1.)),beyond=max(0.,away-size),px=max(eye.w*1.2,.0006); c=moon?mix(c,vec3(.5,.57,.86),.55*exp(-beyond*11.)):mix(c,vec3(1,.8,.46),.85*exp(-beyond*3.6)); if(moon&&beyond<.02&&beyond>0.) c=mix(c,vec3(.72,.76,.95),.35);',
    '  float disc=1.-smoothstep(size-px,size+px,away); if(disc>0.){ vec3 u=normalize(cross(vec3(0,1,0),orb.xyz)),v=cross(orb.xyz,u); vec2 m=vec2(dot(d,u),dot(d,v))/size; vec3 k=orbly(); if(moon) k*=mist(m*1.7+6.3)>.58?vec3(.86,.86,.89):vec3(1); c=mix(c,k,disc); } }',
    ' if(clouds>0.&&h>0.&&!on(sSpace)){ vec2 p=d.xz/(h+.3); p=vec2(p.x*.96-p.y*.28,p.x*.28+p.y*.96)*vec2(1.25,1.9)+vec2(11.3,5.9); float v=heaps(p),t=.72-.26*clouds,e=.012; if(orb.w>.5){ float g=acos(clamp(dot(d,orb.xyz),-1.,1.)); v-=.22*(1.-smoothstep(.05,orb.w<1.5?.2:.13,g)); } float body=smoothstep(t,t+e,v)*smoothstep(.01,.07,h),hi=smoothstep(t+.035,t+.035+e,heaps(p+vec2(0.,.07))); vec3 lit=hour>1.5?mix(zenith.rgb,horizon.rgb,.5)*1.35:mix(vec3(1),light.rgb,.5),dark=mix(lit,mix(zenith.rgb,horizon.rgb,.75),.34); c=mix(c,mix(dark,lit,hi),body*.96); }',
    ' return c; }',
    'void main(){',
    ' ivec2 px=ivec2(gl_FragCoord.xy),q=px-r.xy,most=textureSize(color,0)-1,base=r.zw+q*fine; vec2 mid=vec2(base)+float(fine)*.5; vec3 sum=vec3(0); float rule=0.,seen=0.;',
    // 구석과 좁은 틈은 조금 어둡다
    ' ivec2 m=base+fine/2; uvec2 who2=texelFetch(far,m,0).rg; int who=int(who2.g); float dark=0.,fm=uintBitsToFloat(who2.r);',
    ' if(who!=0&&!soft(who&255)&&(who&255)!=kLamp){ vec3 n=openWay(texelFetch(way,m,0)).xyz,p=ray(vec2(m)+.5)*fm; float reach=clamp(.42/(fm*eye.w),3.,22.*float(fine)),turn=.4*dice(vec2(px)); for(int i=0;i<28;i++){ float a=turn+float(i)*2.39996,k=sqrt((float(i)+.5)/28.)*reach; ivec2 z=clamp(m+ivec2(vec2(cos(a),sin(a))*k),ivec2(0),most); uvec2 g=texelFetch(far,z,0).rg; if(g.g==0u) continue; vec3 v=ray(vec2(z)+.5)*uintBitsToFloat(g.r)-p; float l=length(v); dark+=max(0.,dot(v,n)/max(l,.01)-.12)*(1.-smoothstep(.15,.75,l)); } dark=min(1.,dark/28.*1.7); }',
    ' for(int y=0;y<fine;y++) for(int x=0;x<fine;x++){',
    '  ivec2 p=clamp(base+ivec2(x,y),ivec2(0),most); uvec2 fi=texelFetch(far,p,0).rg; int i=int(fi.g); vec3 d=ray(vec2(p)+.5),c; float f=uintBitsToFloat(fi.r);',
    // 바닥은 보이지 않고 그 위의 그림자만 보인다
    '  if((i&255)==kShade){ vec3 at=eye.xyz+d*f; float sh=beam.w>0.&&(sun*vec4(at,1.)).z<.999?(1.-sunlit(at,vec3(0,1,0)))*min(1.,beam.w*1.6):0.,v=max(sh*.36,min(.5,dark*.62))*(1.-cloudy(f)); sum+=vec3(.13,.12,.24)*v; seen+=v; continue; }',
    '  if(i==0){ f=400.; if(on(sNoSky)) continue; c=heaven(d); } else {',
    '   vec4 a=texelFetch(color,p,0),g=openWay(texelFetch(way,p,0)); vec3 n=normalize(g.xyz),at=eye.xyz+d*f; int kind=i&255; float dir=dot(n,beam.xyz),lit=0.;',
    '   if(beam.w>0.){ float sh=on(sNoShadow)?1.:sunlit(at,n); if(soft(kind)){ float t=dir*.62+(dice(floor(a.rg*97.))-.5)*.4+.12; lit=(t>.34?1.:t>.02?.55:0.)*mix(.45,1.,sh); } else lit=sh*smoothstep(.02,.1,dir); lit*=beam.w; }',
    '   vec3 mirror=vec3(0); if(on(sWhite)&&kind!=kLamp&&kind!=kShine&&kind!=kWater&&kind!=kSea&&kind!=kFall&&kind!=kWire&&kind!=kBloom){ float v=n.y+(mist(at.xz*1.6)-.5)*.34+(mist(at.xy*.9+at.z*.7)-.5)*.2,k=(soft(kind)?smoothstep(.42,.5,n.y+(dice(floor(a.rg*97.)+3.)-.5)*.7)*.92:smoothstep(.52,.56,v))*step(.5,open(at)); a.rgb=mix(a.rgb,vec3(.955,.97,1.),k); a.a*=1.-.9*k; }',
    '   else if(weather>.5&&weather<1.5&&!soft(kind)&&n.y>.3&&kind!=kWater&&kind!=kSea){ float o=open(at); if(o>0.){ a.rgb*=1.-.2*o; float pool=n.y>.97&&kind!=kGrass?smoothstep(.55,.565,mist(at.xz*.37+2.7)*.66+mist(at.xz*1.5)*.34):0.,shine=o*(pool*.72+(n.y>.97?.13:0.)); vec3 v=normalize(d),t3=vec3(v.x,-v.y,v.z); a.rgb*=1.-.5*shine; mirror=mix(horizon.rgb,zenith.rgb,clamp(t3.y*1.3,0.,1.))*shine*.62; for(int j=0;j<bulbs;j++){ if(bulbColor[j].w<=0.) continue; vec3 b=bulbAt[j].xyz-at; float t=dot(b,t3); if(t>0.) mirror+=bulbColor[j].rgb*shine*.9*exp(-length((b-t3*t)*vec3(1,.42,1))*1.7); }',
    '    if(f<16.&&n.y>.97){ vec2 u=at.xz/.55,s=floor(u); float h=dice(s+5.5); if(h>.55){ float l=length(fract(u)-.5-(vec2(dice(s+1.1),dice(s+9.2))-.5)*.4),e=.05+.22*fract(h*37.); mirror+=.34*o*(1.-smoothstep(.012,.03,abs(l-e)))*haze.rgb; } } a.a*=1.-.6*pool*o; } }',
    '   float k=.95+.05*dot(n,vec3(.3,.8,.5))-.045*abs(n.x); vec3 low=shade.rgb; if(soft(kind)&&a.r>a.g*1.06&&a.b>a.g) low=mix(low,vec3(1.,.86,.9)*dot(low,vec3(.36)),.75); vec3 high=light.rgb; if(kind==kSea||kind==kWater){ high=mix(high,vec3(dot(high,vec3(.34))),.7); if(hour>.5&&hour<1.5) a.rgb=mix(a.rgb,horizon.rgb,.2); } c=a.rgb*mix(low,high,lit)*k;',
    '   for(int j=0;j<bulbs;j++){ vec3 v=bulbAt[j].xyz-at; float l=length(v),t=clamp(1.-l/bulbAt[j].w,0.,1.); if(t<=0.) continue; t*=.35+.65*clamp(dot(n,v/max(l,.01))+.15,0.,1.); t=smoothstep(0.,1.,t); t=mix(t,floor(t*4.+.5)/4.,.45); c+=a.rgb*bulbColor[j].rgb*t; }',
    '   c+=mirror; float glow=max(0.,g.a); c=mix(c,a.rgb*1.06,glow); c*=1.-dark*.42*(1.-glow); float h=cloudy(f); c=mix(c,haze.rgb,h*(1.-.5*glow)); rule+=a.a*(1.-h*.8)*(1.-.6*glow); }',
    '  for(int j=0;j<bulbs;j++){ float w=bulbColor[j].w; if(w<=0.) continue; vec3 v=bulbAt[j].xyz-eye.xyz; float z=dot(v,normalize(cross(up.xyz,right.xyz))); if(z<.2||f<z-.6) continue; float l=length(v/z-d)*z; c+=bulbColor[j].rgb*w*(.55*exp(-l*3.2)+.2*exp(-l*.95)); }',
    '  sum+=c; seen+=1.; }',
    ' float all=float(fine*fine); vec3 c=seen>0.?clamp(sum/seen,0.,1.):vec3(0); float whole=seen/all;',
    ' vec2 pen=mid; if(wobble>0.){ vec2 u=(vec2(px)+.5)/grain; pen+=(vec2(mist(u*.017),mist(u*.017+31.7))-.5)*wobble*float(fine)*1.7+(vec2(mist(u*.06+5.5),mist(u*.06+77.1))-.5)*wobble*float(fine)*.35; }',
    ' float cover=0.; int around=int(ceil(line*float(fine)*.5*1.6+1.5)); ivec2 o=ivec2(floor(pen)); for(int y=-around;y<=around;y++) for(int x=-around;x<=around;x++){ ivec2 z=o+ivec2(x,y); if(any(lessThan(z,ivec2(0)))||any(greaterThan(z,most))) continue; vec2 e=texelFetch(edge,z,0).rg; if(e.r<=0.) continue; float d=distance(vec2(z)+.85,pen); cover=max(cover,clamp((e.r*16.-d)/float(fine)+.5,0.,1.)*e.g); }',
    ' float t=max(cover,rule/all*.62)*ink.a;',
    ' if(weather>.5&&(weather<2.5||weather>3.5)){ float rim,near=who==0?400.:fm; vec4 v=falling((vec2(px)+.5)/grain,ray(mid),near,rim); c=mix(c,v.rgb/max(v.a,1e-3),v.a); whole=max(whole,v.a); t*=1.-v.a*.92; if(on(sBare)) t=max(t,rim*ink.a); }',
    ' float g=dot(c,vec3(.299,.587,.114));',
    ' if(style==1) c=mix(vec3(g),c,.62)*.5+.5; else if(style==2) c=vec3(pow(g,.9));',
    ' else if(style==3){ float v=1.-smoothstep(.05,.8,g),a=.785; v=v<.2?0.:v<.42?.1:v<.62?.2:v<.8?.34:v<.955?.58:1.; vec2 u=vec2(px)+.5; u=vec2(u.x*cos(a)-u.y*sin(a),u.x*sin(a)+u.y*cos(a))/dots; vec2 f=fract(u)-.5; float rad=v>.5?sqrt((1.-v)/3.1416):sqrt(v/3.1416),d=length(v>.5?fract(u+.5)-.5:f),k=clamp((rad-d)*dots+.5,0.,1.); c=v>=1.?vec3(0):v<=0.?vec3(1):vec3(v>.5?k:1.-k); }',
    ' oPaint=vec4(c*whole,whole); oLines=vec4(ink.rgb*t,t); }'
  ].join('\n');

  // ---------------------------------------------------------------- 벡터와 행렬(행 우선)
  function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; } function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; } function times(a, k) { return [a[0] * k, a[1] * k, a[2] * k]; } function plus(a, b) { return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]; } function unit(a) { return times(a, 1 / Math.sqrt(dot(a, a))); }
  function row(v, w) { return [v[0], v[1], v[2], w || 0]; } function flat(l) { return new Float32Array([].concat(l[0], l[1], l[2], l[3])); } var ONE = flat([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]);

  // ---------------------------------------------------------------- 무대
  function Stager(gear) {
    var gl = this.gl = gear.gl; this.gear = gear; this.clip = gl.getExtension('EXT_clip_control'); this.sharp = gl.getExtension('EXT_texture_filter_anisotropic'); this.programs = {}; this.vao = gl.createVertexArray(); this.buffer = gl.createBuffer(); this.none = gl.createVertexArray(); this.count = 0; this.signs = null; this.map = null; this.above = null; this.parts = null; this.mapFor = ''; this.covered = false; this.lamps = []; this.spot = null;
    gl.bindVertexArray(this.vao); gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer); [[0, 3, gl.FLOAT, false, 0], [1, 4, gl.INT_2_10_10_10_REV, true, 12], [2, 2, gl.FLOAT, false, 16], [3, 4, gl.UNSIGNED_BYTE, true, 24]].forEach(function (a) { gl.enableVertexAttribArray(a[0]); gl.vertexAttribPointer(a[0], a[1], a[2], a[3], 32, a[4]); }); gl.enableVertexAttribArray(4); gl.vertexAttribIPointer(4, 1, gl.UNSIGNED_INT, 32, 28); gl.bindVertexArray(null);
    this.start('place', PLACE_VS, PLACE_FS); this.start('cast', CAST_VS, CAST_FS); this.start('edge', WHOLE_VS, EDGE_FS); this.start('join', WHOLE_VS, JOIN_FS);
  }
  Stager.prototype = {
    // 셰이더는 먼저 맡겨 두고(칩 회사 프로그램이 옆에서 번역한다) 쓸 때 확인한다
    start: function (n, vs, fs) { var gl = this.gl, p = gl.createProgram(), head = HEAD + (this.clip ? '#define CLIP\n' : '') + STAGE; [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]].forEach(function (x) { var h = gl.createShader(x[0]); gl.shaderSource(h, head + x[1]); gl.compileShader(h); gl.attachShader(p, h); }); gl.linkProgram(p); this.programs[n] = {p: p, u: null}; },
    ready: function () { var gl = this.gl, k = gl.getExtension('KHR_parallel_shader_compile'), l = Object.values(this.programs); return new Promise(function (yes) { (function look() { if (!k || gl.isContextLost() || l.every(function (o) { return gl.getProgramParameter(o.p, k.COMPLETION_STATUS_KHR); })) yes(); else setTimeout(look, 30); })(); }); },
    use: function (n, v) {
      var gl = this.gl, o = this.programs[n]; gl.useProgram(o.p);
      if (!o.u) { if (!gl.getProgramParameter(o.p, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error('shader ' + n + ': ' + gl.getProgramInfoLog(o.p) + gl.getAttachedShaders(o.p).map(function (h) { return gl.getShaderInfoLog(h); }).join('\n')); o.u = []; var c = gl.getProgramParameter(o.p, gl.ACTIVE_UNIFORMS) || 0, units = 0; for (var i = 0; i < c; i++) { var a = gl.getActiveUniform(o.p, i), l = gl.getUniformLocation(o.p, a.name), u = {n: a.name.replace('[0]', ''), l: l, t: a.type, many: a.size > 1}; if (a.type === gl.SAMPLER_2D || a.type === gl.UNSIGNED_INT_SAMPLER_2D || a.type === gl.SAMPLER_2D_SHADOW) { u.unit = units++; gl.uniform1i(l, u.unit); } o.u.push(u); } }
      o.u.forEach(function (u) { var x = v[u.n]; if (u.unit !== undefined) { gl.activeTexture(gl.TEXTURE0 + u.unit); gl.bindTexture(gl.TEXTURE_2D, x); return; } if (u.many) { gl.uniform4fv(u.l, x); return; } switch (u.t) { case gl.FLOAT: gl.uniform1f(u.l, x); break; case gl.INT: gl.uniform1i(u.l, x); break; case gl.FLOAT_VEC2: gl.uniform2f(u.l, x[0], x[1]); break; case gl.FLOAT_VEC4: gl.uniform4f(u.l, x[0], x[1], x[2], x[3]); break; case gl.INT_VEC4: gl.uniform4i(u.l, x[0], x[1], x[2], x[3]); break; case gl.FLOAT_MAT4: gl.uniformMatrix4fv(u.l, true, x); break; } });
    },
    texture: function (f, w, h) { var gl = this.gl, t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, 1, f, w, h); [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]].forEach(function (p) { gl.texParameteri(gl.TEXTURE_2D, p[0], p[1]); }); return t; },
    // 그림자 지도: 비교하며 읽는 깊이 그림
    depth: function (n) { var gl = this.gl, t = this.texture(gl.DEPTH_COMPONENT24, n, n), f = gl.createFramebuffer(); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_MODE, gl.COMPARE_REF_TO_TEXTURE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_COMPARE_FUNC, gl.LEQUAL); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, t, 0); gl.drawBuffers([gl.NONE]); gl.readBuffer(gl.NONE); return {t: t, f: f, n: n}; },

    // 만들어진 장소를 받는다. 간판의 글자는 atlas 캔버스에 적혀 있다.
    take: function (b, spot) {
      var gl = this.gl; this.spot = spot; this.count = b.count; this.lamps = b.lamps; this.mapFor = ''; this.covered = false; gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer); gl.bufferData(gl.ARRAY_BUFFER, b.corners, gl.STATIC_DRAW);
      if (this.signs) gl.deleteTexture(this.signs); var t = this.signs = gl.createTexture(), a = b.atlas; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, a); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE); if (this.sharp) gl.texParameterf(gl.TEXTURE_2D, this.sharp.TEXTURE_MAX_ANISOTROPY_EXT, Math.min(8, gl.getParameter(this.sharp.MAX_TEXTURE_MAX_ANISOTROPY_EXT)));
    },
    // 같은 무대에서 모양만 바뀌었다(자세를 잡는 인형). 간판은 atlas를 줄 때만 바꾼다.
    change: function (b, spot) { var gl = this.gl; if (b.atlas || !this.signs) { this.take(b, spot); return; } this.spot = spot; this.count = b.count; this.lamps = b.lamps; this.mapFor = ''; this.covered = false; gl.bindVertexArray(null); gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer); gl.bufferData(gl.ARRAY_BUFFER, b.corners, gl.DYNAMIC_DRAW); },
    cast: function (m, v, bias) { var gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, m.f); gl.viewport(0, 0, m.n, m.n); gl.disable(gl.SCISSOR_TEST); gl.disable(gl.BLEND); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.LESS); gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT); if (bias >= 0) { if (bias) { gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(2.2, bias); } this.use('cast', v); gl.bindVertexArray(this.vao); gl.drawArrays(gl.TRIANGLES, 0, this.count); gl.disable(gl.POLYGON_OFFSET_FILL); } gl.disable(gl.DEPTH_TEST); },
    shadow: function (s, v) {
      var l = s.light(), a = this.spot.body, f = unit(l.beam), r = unit(cross([0, 1, 0], f)), u = cross(f, r), lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9]; for (var i = 0; i < 8; i++) { var p = [a[i & 1 ? 3 : 0], a[i & 2 ? 4 : 1], a[i & 4 ? 5 : 2]], q = [dot(p, r), dot(p, u), dot(p, f)]; for (var k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], q[k]); hi[k] = Math.max(hi[k], q[k]); } }
      var d = [hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]]; v.sun = flat([row(times(r, 2 / d[0]), -(hi[0] + lo[0]) / d[0]), row(times(u, 2 / d[1]), -(hi[1] + lo[1]) / d[1]), row(times(f, -1 / d[2]), hi[2] / d[2]), [0, 0, 0, 1]]);
      var key = [s.hour, s.lamps, s.weather, l.beam].join(); if (this.mapFor === key) return; if (!this.map) this.map = this.depth(Math.min(this.mapSize || 4096, AB.room.phone ? 2048 : 4096, this.gear.most)); this.cast(this.map, v, l.power > 0 ? 1.5 : -1); this.mapFor = key;
    },
    roof: function (s, v) { var a = this.spot.body, d = [a[3] - a[0], a[4] - a[1], a[5] - a[2]], high = d[1] + 4; v.top = flat([[2 / d[0], 0, 0, -(a[0] + a[3]) / d[0]], [0, 0, 2 / d[2], -(a[2] + a[5]) / d[2]], [0, -1 / high, 0, (a[4] + 2) / high], [0, 0, 0, 1]]); if (this.covered || !(s.white() || s.weather)) return; if (!this.above) this.above = this.depth(AB.room.phone ? 1024 : 2048); this.cast(this.above, Object.assign({}, v, {flags: v.flags | 128}), 0); this.covered = true; },
    stage: function (s, w, h, fine, scale) {
      var l = s.light(), t = Math.tan(s.lens * Math.PI / 360), k = Math.sqrt(w / h), tx = t * k, ty = t / k, x = s.axes(), r = x[0], u = x[1], f = x[2], shift = 0, a = s.turn * Math.PI / 180; if (s.straight && Math.abs(s.tilt) < 60) { shift = Math.tan(s.tilt * Math.PI / 180); f = [-Math.sin(a), 0, -Math.cos(a)]; u = [0, 1, 0]; r = [Math.cos(a), 0, -Math.sin(a)]; }
      var p = this.spot, i = AB.rgb(s.ink), flags = s.sky ? 0 : 1; if (p.inside) flags |= 4; if (!s.lamps) flags |= 8; if (s.white()) flags |= 16; if (s.style === 4) flags |= 32; if (p.space) flags |= 64; var weather = p.space ? 0 : s.weather, clouds = weather === 1 || weather === 2 ? Math.max(0.75, s.clouds) : weather === 3 ? 0 : s.clouds;
      return {see: ONE, sun: ONE, top: ONE, eye: [s.x, s.y, s.z, 2 * tx / (w * fine)], right: row(times(r, tx)), up: row(times(u, ty)), front: row(plus(f, times(u, shift))), beam: row(unit(l.beam), l.power), orb: row(s.orbWay(), s.orbSeen() ? s.hour === 2 ? 1 : 2 : 0), light: row(l.light), shade: row(l.shade), zenith: row(l.zenith), horizon: row(l.horizon), haze: row(l.haze, l.thick), ink: [i[0], i[1], i[2], 1], full: [w * fine, h * fine], from: [0, 0], line: Math.max(0.9, s.line * scale), wobble: s.hand * 3.2 * scale, hour: s.hour, clouds: clouds, fine: fine, bulbs: 0, flags: flags, style: s.style === 4 ? 0 : s.style, grain: scale, dots: Math.max(4, 10.5 * scale), season: s.season, weather: weather};
    },
    see: function (s, x0, x1, y0, y1) {
      var r = s.right, u = s.up, f = s.front, a = dot(r, r), b = dot(u, u), n = unit(cross(u, r)), e = s.eye, d = dot(f, n), shift = dot(f, u) / b; function line(v) { return [v[0], v[1], v[2], -dot(v, e)]; } function mix(p, q, k, m) { return p.map(function (v, i) { return (v - q[i] * k) * m; }); }
      var z = line(times(n, 1 / d)), px = line(times(r, 1 / a)), py = mix(line(times(u, 1 / b)), z, shift, 1); return flat([mix(px, z, (x0 + x1) / 2, 2 / (x1 - x0)), mix(py, z, (y0 + y1) / 2, 2 / (y1 - y0)), [0, 0, 0, 0.06], z]);
    },
    room: function (side) {
      var gl = this.gl, o = this.parts; if (o && o.side === side) return o; if (o) { [o.color, o.way, o.far, o.edge].forEach(function (t) { gl.deleteTexture(t); }); gl.deleteRenderbuffer(o.depth); gl.deleteFramebuffer(o.f); gl.deleteFramebuffer(o.e); }
      o = this.parts = {side: side, color: this.texture(gl.RGBA8, side, side), way: this.texture(gl.RGBA8, side, side), far: this.texture(gl.RG32UI, side, side), edge: this.texture(gl.RG8, side, side), depth: gl.createRenderbuffer(), f: gl.createFramebuffer(), e: gl.createFramebuffer()}; gl.bindRenderbuffer(gl.RENDERBUFFER, o.depth); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT32F, side, side); gl.bindFramebuffer(gl.FRAMEBUFFER, o.f); [o.color, o.way, o.far].forEach(function (t, i) { gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, gl.TEXTURE_2D, t, 0); }); gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, o.depth); gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1, gl.COLOR_ATTACHMENT2]); if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE && !gl.isContextLost()) throw new Error('place buffers'); gl.bindFramebuffer(gl.FRAMEBUFFER, o.e); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, o.edge, 0); return o;
    },
    // 같은 크기의 두 그림(칠, 선)에 그린다. scale: 2048 종이에서 1. 조각마다 yield하면 화면이 멈추지 않는다.
    parts_: function (s, scale, fine, paint, lines) {
      var gl = this.gl, self = this, w = paint.w, h = paint.h, margin = 12 * fine + 24, side = Math.min(1536, Math.max(w, h) * fine) + margin * 2, o = this.room(side), inner = Math.floor((side - margin * 2) / fine), g = this.stage(s, w, h, fine, scale), dusk = s.hour !== 0, eye = [s.x, s.y, s.z]; this.shadow(s, g); this.roof(s, g);
      function far(l) { return Math.hypot(l[0] - eye[0], l[1] - eye[1], l[2] - eye[2]); } var k = this.spot.inside ? 0.42 : s.hour === 2 ? 1 : 0.45, l = this.lamps.filter(function (l) { return l[6] || (s.lamps && (self.spot.inside ? s.hour === 2 : dusk)); }).sort(function (a, b) { return far(a) - far(b); }).slice(0, 40), at = new Float32Array(160), color = new Float32Array(160); l.forEach(function (b, i) { var c = AB.rgb(b[3]); at.set([b[0], b[1], b[2], b[4]], i * 4); color.set([c[0] * k, c[1] * k, c[2] * k, b[5] * k], i * 4); }); g.bulbs = l.length;
      if (!this.target) this.target = gl.createFramebuffer(); var jobs = [];
      for (var oy = 0; oy < h; oy += inner) for (var ox = 0; ox < w; ox += inner) (function (ox, oy) { jobs.push(function () {
        var fx = ox * fine - margin, fy = oy * fine - margin; g.from = [fx, fy]; g.see = self.see(g, fx / g.full[0] * 2 - 1, (fx + side) / g.full[0] * 2 - 1, 1 - (fy + side) / g.full[1] * 2, 1 - fy / g.full[1] * 2);
        gl.disable(gl.BLEND); gl.disable(gl.SCISSOR_TEST); gl.bindFramebuffer(gl.FRAMEBUFFER, o.f); gl.viewport(0, 0, side, side); gl.clearBufferfv(gl.COLOR, 0, [0, 0, 0, 0]); gl.clearBufferfv(gl.COLOR, 1, [0, 0, 0, 0]); gl.clearBufferuiv(gl.COLOR, 2, [0, 0, 0, 0]); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.GREATER); gl.clearBufferfv(gl.DEPTH, 0, [0]);
        if (self.clip) self.clip.clipControlEXT(self.clip.LOWER_LEFT_EXT, self.clip.ZERO_TO_ONE_EXT); self.use('place', Object.assign({signs: self.signs}, g)); gl.bindVertexArray(self.vao); gl.drawArrays(gl.TRIANGLES, 0, self.count); if (self.clip) self.clip.clipControlEXT(self.clip.LOWER_LEFT_EXT, self.clip.NEGATIVE_ONE_TO_ONE_EXT); gl.disable(gl.DEPTH_TEST);
        gl.bindVertexArray(self.none); gl.bindFramebuffer(gl.FRAMEBUFFER, o.e); self.use('edge', Object.assign({way: o.way, far: o.far}, g)); gl.drawArrays(gl.TRIANGLES, 0, 3);
        gl.bindFramebuffer(gl.FRAMEBUFFER, self.target); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, paint.t, 0); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT1, gl.TEXTURE_2D, lines.t, 0); gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]); gl.viewport(0, 0, w, h); gl.enable(gl.SCISSOR_TEST); gl.scissor(ox, oy, Math.min(inner, w - ox), Math.min(inner, h - oy));
        self.use('join', Object.assign({color: o.color, way: o.way, far: o.far, edge: o.edge, map: self.map.t, above: (self.above || self.map).t, bulbAt: at, bulbColor: color, r: [ox, oy, margin, margin]}, g)); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.disable(gl.SCISSOR_TEST);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, null, 0); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT1, gl.TEXTURE_2D, null, 0); gl.bindVertexArray(null); gl.flush();
      }); })(ox, oy); return jobs;
    },
    draw: function (s, scale, fine, paint, lines) { this.parts_(s, scale, fine, paint, lines).forEach(function (f) { f(); }); },
    // 큰 그림: 조각 사이에 화면이 숨을 쉰다
    drawLater: function (s, scale, fine, paint, lines) { var gl = this.gl, self = this, me = this.job = (this.job || 0) + 1; return this.parts_(s, scale, fine, paint, lines).reduce(function (p, f) { return p.then(function () { if (self.job !== me) throw new Error('stopped'); f(); var w = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); gl.flush(); var from = performance.now(); return new Promise(function (yes, no) { (function look() { if (gl.isContextLost()) { no(new Error('lost')); return; } if (gl.clientWaitSync(w, 0, 0) === gl.TIMEOUT_EXPIRED) { if (performance.now() - from < 4000) { setTimeout(look, 8); return; } gl.finish(); } gl.deleteSync(w); yes(); })(); }); }); }, Promise.resolve()); },
    close: function () { var gl = this.gl, o = this.parts; this.job = (this.job || 0) + 1; if (o) { [o.color, o.way, o.far, o.edge].forEach(function (t) { gl.deleteTexture(t); }); gl.deleteRenderbuffer(o.depth); gl.deleteFramebuffer(o.f); gl.deleteFramebuffer(o.e); this.parts = null; } [this.map, this.above].forEach(function (m) { if (m) { gl.deleteTexture(m.t); gl.deleteFramebuffer(m.f); } }); this.map = this.above = null; this.mapSize = 0; this.mapFor = ''; this.covered = false; if (this.signs) gl.deleteTexture(this.signs); this.signs = null; gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer); gl.bufferData(gl.ARRAY_BUFFER, 4, gl.STATIC_DRAW); this.count = 0; void R; }
  };
  AB.Stager = Stager;
})();

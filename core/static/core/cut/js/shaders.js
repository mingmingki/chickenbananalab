// The programs of the graphics chip. Numbers follow the Mac program, so a film looks the same in both.
// Everywhere: y runs down, colours are premultiplied when they leave a program.
export const VS = `#version 300 es
in vec2 p; uniform mat3 M; uniform vec2 O; uniform float F; out vec2 v;
void main(){ v=p; vec3 q=M*vec3(p,1.0); vec2 c=q.xy/O*2.0-1.0; gl_Position=vec4(c.x,F*c.y,0.0,1.0); }`;

const LIB = `#version 300 es
precision highp float; precision highp int; precision highp sampler3D;
in vec2 v; out vec4 o; uniform sampler2D T; uniform vec2 R; uniform float a,t,S;
float lum(vec3 c){return dot(c,vec3(0.2126,0.7152,0.0722));}
vec3 lin(vec3 c){return pow(max(c,0.0),vec3(2.2));} vec3 gam(vec3 c){return pow(max(c,0.0),vec3(1.0/2.2));}
vec3 ev(vec3 c,float e){return gam(lin(c)*exp2(e));}
vec3 scr(vec3 x,vec3 y){return 1.0-(1.0-clamp(x,0.0,1.0))*(1.0-clamp(y,0.0,1.0));}
float ss(float x,float y,float q){float k=clamp((q-x)/(y-x),0.0,1.0);return k*k*(3.0-2.0*k);}
float hash(vec2 p){vec3 q=fract(vec3(p.xyx)*0.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
vec3 softl(vec3 b,vec3 s){vec3 d=mix(sqrt(max(b,0.0)),((16.0*b-12.0)*b+4.0)*b,vec3(lessThanEqual(b,vec3(0.25))));return mix(b+(2.0*s-1.0)*(d-b),b-(1.0-2.0*s)*b*(1.0-b),vec3(lessThanEqual(s,vec3(0.5))));}
vec3 ctl(vec3 c,float s,float k,float b){c=mix(vec3(lum(c)),c,s);return clamp((c-0.5)*k+0.5+b,0.0,1.0);}
vec4 px(vec2 q){vec4 c=texture(T,clamp(q,0.5/R,1.0-0.5/R));return vec4(c.rgb/max(c.a,0.001),c.a);}
`;

export const COPY = LIB + `uniform float A; void main(){ o=texture(T,v)*A; }`;
export const FILL = LIB + `uniform vec4 C; void main(){ o=vec4(C.rgb*C.a,C.a); }`;
/** One direction of a soft blur; `D` is the step in parts of the picture, sigma is in steps. */
export const BLUR = LIB + `uniform vec2 D; uniform float G; void main(){ vec4 s=texture(T,v); float w=1.0; for(int i=1;i<=9;i++){ float x=float(i)*2.0-0.5; float k=exp(-x*x/(2.0*G*G))*2.0; if(k<0.002)break; s+=(texture(T,v+D*x)+texture(T,v-D*x))*k; w+=2.0*k; } o=s/w; }`;
export const HALF = LIB + `uniform vec2 D; void main(){ o=0.25*(texture(T,v+D*vec2(-0.25,-0.25))+texture(T,v+D*vec2(0.25,-0.25))+texture(T,v+D*vec2(-0.25,0.25))+texture(T,v+D*vec2(0.25,0.25))); }`;

// ---- a film with all its colours --------------------------------------------
const HSL = `
vec3 hsl(vec3 c){float hi=max(c.r,max(c.g,c.b)),lo=min(c.r,min(c.g,c.b)),l=(hi+lo)*0.5,d=hi-lo;if(d<1e-6)return vec3(0.0,0.0,l);float s=l>0.5?d/max(1e-6,2.0-hi-lo):d/max(1e-6,hi+lo);float h=hi==c.r?(c.g-c.b)/d+(c.g<c.b?6.0:0.0):hi==c.g?(c.b-c.r)/d+2.0:(c.r-c.g)/d+4.0;return vec3(h*60.0,min(1.0,s),l);}
float hf(float p,float q,float n){n=fract(n);if(n<1.0/6.0)return p+(q-p)*6.0*n;if(n<0.5)return q;if(n<2.0/3.0)return p+(q-p)*(2.0/3.0-n)*6.0;return p;}
vec3 rgb(vec3 x){if(x.y<1e-6)return vec3(x.z);float q=x.z<0.5?x.z*(1.0+x.y):x.z+x.y-x.z*x.y,p=2.0*x.z-q,k=x.x/360.0;return vec3(hf(p,q,k+1.0/3.0),hf(p,q,k),hf(p,q,k-1.0/3.0));}`;
/** Pulls the soft edge of a small mask to the edges of the picture: places of the same colour belong together. */
export const REFINE = LIB + `uniform mat3 U; uniform sampler2D K; uniform vec2 N; void main(){ vec3 c=texture(T,(U*vec3(v,1.0)).xy).rgb; float a=texture(K,v).r, s=0.0, n=0.0; if(a<0.02||a>0.98){ float e=0.0; for(int i=0;i<4;i++){ vec2 d=vec2(i<2?float(i*2-1):0.0,i<2?0.0:float(i*2-5))*2.0/N; e=max(e,abs(texture(K,v+d).r-a)); } if(e<0.05){ o=vec4(a); return; } }
  for(int j=-3;j<=3;j++) for(int i=-3;i<=3;i++){ vec2 d=vec2(float(i),float(j))*1.35/N, p=v+d; vec3 q=texture(T,(U*vec3(p,1.0)).xy).rgb-c; float w=exp(-dot(q,q)*90.0-float(i*i+j*j)*0.09); s+=texture(K,p).r*w; n+=w; } o=vec4(s/n); }`;
export const FILM = LIB + HSL + `
uniform mat3 U,V0; uniform float A; uniform int useKey,useMask,useLook,useTable,plain; uniform sampler2D K,BB; uniform sampler3D Q;
uniform vec4 key; uniform vec2 sh; uniform float con,sat,light,much,tmuch; uniform vec3 warm;
uniform float lc,lf,ls,lw,lg,lgr,lbl,ll; uniform vec3 ld,lb; uniform vec4 lm; uniform vec4 back; uniform float vig; uniform vec4 vb;
float bend(float x,float c){return c>=0.0?x+(x*x*(3.0-2.0*x)-x)*c:0.5+(x-0.5)*(1.0+0.55*c);} vec3 bend3(vec3 x,float c){return vec3(bend(x.r,c),bend(x.g,c),bend(x.b,c));}
float one(float v,float d,float h){float x=bend(clamp(v,0.0,1.0),lc);x+=ll*4.0*x*(1.0-x);x=lf+x*(1.0-lf*1.2);return x+d*(1.0-ss(0.0,0.65,x))*1.6+h*ss(0.35,1.0,x);}
vec3 look(vec3 c){ if(lm.w>0.5){c=vec3(dot(c,lm.rgb));}else{c*=vec3(1.0+lw,1.0+lg,1.0-lw); if(ls!=1.0||lgr!=0.0||lbl!=0.0){vec3 x=hsl(clamp(c,0.0,1.0));float g=ss(60.0,100.0,x.x)*(1.0-ss(150.0,185.0,x.x)),b=ss(180.0,205.0,x.x)*(1.0-ss(250.0,275.0,x.x));x.x+=lgr*g+lbl*b;x.y=min(1.0,x.y*ls);c=rgb(x);}} return vec3(one(c.r,ld.r,lb.r),one(c.g,ld.g,lb.g),one(c.b,ld.b,lb.b)); }
void main(){
  vec2 q=(U*vec3(v,1.0)).xy; vec4 z=texture(T,q); float al=z.a; vec3 c=z.rgb/max(z.a,0.001);
  if(useKey==1){ vec3 x=hsl(c); float d=abs(x.x-key.x); d=min(d,360.0-d); float w=14.0+key.y*0.5, ch=x.y*(1.0-abs(2.0*x.z-1.0)), near=(1.0-ss(w,w+22.0,d))*ss(0.06,0.26,ch); al*=1.0-near; x.y*=1.0-(1.0-ss(w,w+55.0,d))*0.9; c=rgb(x); }
  if(useMask>0){ vec2 u=(V0*vec3(v,1.0)).xy; float m=ss(0.35,0.72,texture(K,u).r); if(useMask==1){ al*=m; } else if(useMask==2){ c=mix(back.rgb,c,m); } else { c=mix(texture(BB,q).rgb,c,m); } }
  if(plain==0){
    if(light!=0.0||warm!=vec3(1.0)) c=clamp(gam(lin(c)*exp2(light)*warm),0.0,1.0);
    if(sh!=vec2(0.0)){ float l=lum(c); if(l>1e-6){ float n=l+sh.x*0.22*ss(0.0,0.16,l)*(1.0-ss(0.2,0.62,l))+sh.y*0.2*ss(0.42,0.78,l)*(1.0-ss(0.86,1.0,l)); c*=clamp(n,0.0,1.0)/l; } }
    if(con!=0.0) c=bend3(min(c,1.0),con);
    if(sat!=0.0){ vec3 x=hsl(min(c,1.0)); x.y=min(1.0,x.y*(sat>0.0?1.0+sat*0.9:1.0+sat)); c=rgb(x); }
    if(useLook==1) c+=(look(c)-c)*much;
    c=clamp(c,0.0,1.0); if(useTable==1) c=mix(c,texture(Q,c*(32.0/33.0)+0.5/33.0).rgb,tmuch);
  }
  if(vig>0.0){ vec2 g=vb.xy+v*vb.zw; float rr=length((g-0.5)*R)*2.0/length(R); c*=1.0-vig*ss(0.62-0.35*vig,1.18,rr); }
  o=vec4(c*al,al)*A;
}`;

export const SHARP = LIB + `uniform float r; void main(){ vec4 c=px(v); vec3 b=(px(v+vec2(r,0.0)/R).rgb+px(v-vec2(r,0.0)/R).rgb+px(v+vec2(0.0,r)/R).rgb+px(v-vec2(0.0,r)/R).rgb+px(v+vec2(r,r)*0.7/R).rgb+px(v-vec2(r,r)*0.7/R).rgb+px(v+vec2(r,-r)*0.7/R).rgb+px(v+vec2(-r,r)*0.7/R).rgb)/8.0; c.rgb=clamp(c.rgb+(c.rgb-b)*a*1.8,0.0,1.0); o=vec4(c.rgb*c.a,c.a); }`;
export const VIGN = LIB + `void main(){ vec4 c=px(v); float rr=length((v-0.5)*R)*2.0/length(R); c.rgb*=1.0-a*ss(0.62-0.35*a,1.18,rr); o=vec4(c.rgb*c.a,c.a); }`;
export const MASK = LIB + `uniform sampler2D K,C; uniform int ring; void main(){ o=texture(T,v)*texture(K,v).r; if(ring==1){ vec4 q=texture(C,v); o=q+o*(1.0-q.a); } }`;
/** Something of the picture below, seen through a form: mosaic and blur. */
export const COVER = LIB + `uniform sampler2D K; uniform float A; void main(){ float m=texture(K,v).a*A; vec4 c=texture(T,gl_FragCoord.xy/R); o=vec4(c.rgb*m,m); }`;
export const BLOCKS = LIB + `uniform float g,L; void main(){ vec2 c=R*0.5, q=(floor((v*R-c)/g)+0.5)*g+c; o=textureLod(T,clamp(q/R,vec2(0.002),vec2(0.998)),L); }`;
export const BLEND = LIB + `uniform sampler2D B; uniform int k; void main(){ vec4 d=texture(T,v),s=texture(B,v); vec3 c=s.rgb/max(s.a,0.001),b=d.rgb,r=c; if(k==1)r=scr(b,c); else if(k==2)r=max(b,c); else if(k==3)r=b*c; else if(k==4)r=mix(1.0-2.0*(1.0-b)*(1.0-c),2.0*b*c,vec3(lessThan(b,vec3(0.5)))); else if(k==5)r=softl(b,c); o=vec4(mix(b,r,s.a),1.0); }`;
export const MIX = LIB + `uniform sampler2D B; void main(){ o=mix(texture(T,v),texture(B,v),a); }`;
export const GROUND = LIB + `void main(){ o=vec4(ev(texture(T,v).rgb,-0.8),1.0); }`;

// ---- effects ------------------------------------------------------------------
// `z` is the untouched point, `c` the colour that leaves, `B` a second picture (blurred, or drawn).
const fx = (body, more = "") => LIB + `uniform sampler2D B; uniform vec4 L[8]; uniform vec4 P;` + more + `
vec3 split(vec2 q,float d){ return vec3(px(q-vec2(d/R.x,0.0)).r,px(q).g,px(q+vec2(d/R.x,0.0)).b); }
vec3 grain(vec3 c,float much,float k){ float n=floor(t*24.0); vec2 g=floor(v*R/max(1.0,k)); float h=hash(g+vec2(fract(sin(n*12.7)*91.3)*900.0,fract(sin(n*7.1)*57.7)*900.0)); return clamp(softl(c,vec3(0.5+(h-0.5)*much)),0.0,1.0); }
void main(){ vec4 z=px(v); vec3 c=z.rgb; float al=z.a; ` + body + ` c=clamp(c,0.0,1.0); o=vec4(c*al,al); }`;
const ONE = (extra = "") => `z=px(q);c=z.rgb;al=z.a;` + extra;
export const FX = {
  over: fx(`vec4 y=texture(B,v); c=mix(c,y.rgb/max(y.a,0.001),y.a);`),
  rain: fx(`c=ctl(ev(c,-0.35*a),1.0-0.35*a,1.0,0.0); vec4 y=texture(B,v); c=mix(c,y.rgb/max(y.a,0.001),y.a);`),
  light: fx(`c=scr(texture(B,v).rgb,c);`),
  fire: fx(`c=scr(texture(B,v).rgb,ev(c,-0.9*a));`),
  glow: fx(`vec4 y=texture(B,v); c=scr(y.rgb*a*0.55,c);`),
  turn: fx(`vec2 g=(v-0.5)*R-P.zw; float co=cos(P.y),si=sin(P.y); g=vec2(co*g.x+si*g.y,-si*g.x+co*g.y)/P.x; vec2 q=g/R+0.5; ${ONE()}`),
  flash: fx(`c=ev(c,P.x);`),
  rgb: fx(`c=split(v,P.x);`),
  glitch: fx(`c=split(v,P.x); for(int i=0;i<5;i++){ if(L[i].w>0.5&&v.y>=L[i].x&&v.y<L[i].x+L[i].y) c=px(vec2(v.x-L[i].z,v.y)).rgb; }`),
  grain: fx(`c=grain(c,0.12+0.45*a,S/540.0);`),
  vhs: fx(`float band=P.x; vec2 q=v; if(v.y>=band-0.05&&v.y<band) q.x-=0.02*a*S/R.x; float d=S*0.008*a; vec3 s=vec3(0.0); for(int i=-3;i<=3;i++){ s+=split(q+vec2(float(i)*0.002*a*S/R.x,0.0),d); } c=s/7.0; float w=max(1.5,S/240.0); c*=1.0-0.3*a*step(0.5,fract(v.y*R.y/(2.0*w))); c=grain(c,0.12+0.2*a,S/400.0);`),
  old: fx(`float g=lum(c); vec3 s=vec3(g*1.07+0.05,g*0.94+0.02,g*0.74); c=mix(c,s,0.35+0.6*a); c=ev(c,P.x); c=grain(c,0.12+0.3*a,S/400.0); float k=0.4+0.5*a, rr=length((v-0.5)*R)*2.0/length(R); c*=1.0-k*ss(0.62-0.35*k,1.18,rr);`),
  mirror: fx(`vec2 q=vec2(v.x>0.5?1.0-v.x:v.x,v.y); ${ONE()}`),
  leak: fx(`for(int i=0;i<3;i++){ float k=max(0.0,1.0-length((v-L[i].xy)*R)/(L[i].z*max(R.x,R.y))); vec3 h=i==0?vec3(1.0,0.45,0.12):i==1?vec3(1.0,0.25,0.3):vec3(1.0,0.75,0.3); c=scr(h*k*L[i].w,c); }`),
  cinema: fx(`if(v.y<P.x||v.y>1.0-P.x) c=vec3(0.0);`),
  finder: fx(`c*=1.0-ss(P.z,P.z*1.06,length(v*R-P.xy));`),
  center: fx(`float r=length(R)*0.5,m=clamp((length((v-0.5)*R)-r*0.3)/(r*0.5),0.0,1.0); vec4 y=texture(B,v); c=mix(c,y.rgb/max(y.a,0.001),m);`),
  tilt: fx(`float m=clamp((1.0-ss(0.1,0.38,v.y))+ss(0.6,0.88,v.y),0.0,1.0); vec4 y=texture(B,v); c=ctl(mix(c,y.rgb/max(y.a,0.001),m),1.0+0.4*a,1.0+0.05*a,0.0);`),
  suck: fx(`float m=clamp((length((v-0.5)*R)/(length(R)*0.5)-0.12)/0.48,0.0,1.0); vec3 s=vec3(0.0); for(int i=0;i<16;i++){ float k=1.0-P.x*(float(i)/15.0); s+=px(0.5+(v-0.5)*k).rgb; } c=mix(c,s/16.0,m);`),
  fish: fx(`vec2 g=(v-0.5)*R; float r=length(R)*0.55,d=length(g)/r; if(d<1.0){ float k=1.0-0.55*a*pow(1.0-d,1.5)*0.9; g*=k; } vec2 q=g/R+0.5; ${ONE()}`),
  three: fx(`vec2 q=v; if(R.x>=R.y) q.x=fract(v.x*3.0)/3.0+1.0/3.0; else q.y=fract(v.y*3.0)/3.0+1.0/3.0; ${ONE()}`),
  four: fx(`vec2 q=fract(v*2.0); ${ONE()}`),
  kaleido: fx(`vec2 g=(v-0.5)*R-vec2(P.x,0.0); float k=3.14159265/8.0,w=atan(g.y,g.x)+P.y; w=abs(mod(w,2.0*k)-k)-P.y; vec2 q=abs(fract(((vec2(cos(w),sin(w))*length(g)+vec2(P.x,0.0))/R+0.5)*0.5)*2.0-1.0); q=1.0-abs(1.0-q); ${ONE()}`),
  sketch: fx(`vec3 q=c; float g=clamp((lum(c)-0.5)*1.05+0.5,0.0,1.0),n=1.0-lum(texture(B,v).rgb); float d=pow(clamp(g/max(0.02,1.0-n),0.0,1.0),2.4); c=mix(q,vec3(d),min(1.0,0.5+a));`),
  comic: fx(`vec3 q=c; vec4 y=texture(B,v); vec3 f=ctl(mix(c,y.rgb,0.5),1.2,1.04,0.07); f=floor(f*6.0+0.5)/6.0; float g=clamp((lum(c)-0.5)*1.05+0.5,0.0,1.0),d=pow(clamp(g/max(0.02,lum(y.rgb)),0.0,1.0),1.6); c=mix(q,f*d,min(1.0,0.5+a));`),
  dots: fx(`vec3 q=c; vec3 f=ctl(c,1.15,1.04,0.07); f=floor(f*9.0+0.5)/9.0; float w=max(3.0,S*0.013); vec2 g=(v-0.5)*R; g=vec2(cos(0.6)*g.x+sin(0.6)*g.y,-sin(0.6)*g.x+cos(0.6)*g.y)/w; vec2 h=fract(g)-0.5; float l=clamp((lum(c)-0.5)*1.1+0.6,0.0,1.0),d=ss(-0.12,0.12,length(h)-0.72*sqrt(1.0-l)); c=mix(q,f*mix(d,1.0,0.55),min(1.0,0.5+a));`),
  edge: fx(`float e=max(1.0,S*0.0026); vec2 d=e/R; float x=lum(px(v+vec2(d.x,0.0)).rgb)-lum(px(v-vec2(d.x,0.0)).rgb),y=lum(px(v+vec2(0.0,d.y)).rgb)-lum(px(v-vec2(0.0,d.y)).rgb),k=lum(px(v+d).rgb)-lum(px(v-d).rgb); float g=clamp(sqrt(x*x+y*y+k*k*0.5)*4.2-0.12,0.0,1.0); c=mix(vec3(1.0,0.22,0.72),vec3(0.1,0.85,1.0),ss(0.1,0.9,(v.x+v.y)*0.5))*g; al=1.0;`),
  neon: fx(`c=ev(ctl(c,0.5,1.0,0.0),-0.8-2.4*a); vec3 e=texture(B,v).rgb; c=scr(e,c); c=scr(ev(texture(C,v).rgb,1.1),c);`, `uniform sampler2D C;`),
  duo: fx(`vec3 q=c; float g=lum(ctl(c,0.0,1.08,0.06)); vec3 k=vec3(0.141,0.039,0.322); k=mix(k,vec3(0.478,0.122,0.478),clamp(g/0.28,0.0,1.0)); k=mix(k,vec3(0.941,0.337,0.478),clamp((g-0.28)/0.27,0.0,1.0)); k=mix(k,vec3(1.0,0.78,0.42),clamp((g-0.55)/0.27,0.0,1.0)); k=mix(k,vec3(1.0,0.953,0.812),clamp((g-0.82)/0.18,0.0,1.0)); c=mix(q,k,min(1.0,0.5+a));`),
  heat: fx(`vec3 q=c; float g=lum(ctl(c,0.0,1.25,0.0)); vec3 k=vec3(0.02,0.008,0.12); k=mix(k,vec3(0.23,0.06,0.55),clamp(g/0.22,0.0,1.0)); k=mix(k,vec3(0.76,0.094,0.357),clamp((g-0.22)/0.24,0.0,1.0)); k=mix(k,vec3(1.0,0.478,0.0),clamp((g-0.46)/0.22,0.0,1.0)); k=mix(k,vec3(1.0,0.89,0.302),clamp((g-0.68)/0.2,0.0,1.0)); k=mix(k,vec3(1.0),clamp((g-0.88)/0.12,0.0,1.0)); c=mix(q,k,min(1.0,0.5+a));`),
  night: fx(`vec3 q=c; float g=lum(ev(ctl(c,0.0,1.2,0.0),0.5)); vec3 k=grain(mix(vec3(0.01,0.07,0.02),vec3(0.5,1.0,0.45),clamp(g,0.0,1.0)),0.435,S/540.0); float rr=length((v-0.5)*R)*2.0/length(R); k*=1.0-0.7*ss(0.38,1.18,rr); c=mix(q,k,min(1.0,0.5+a));`),
  negative: fx(`c=1.0-c;`),
  disco: fx(`c=ev(c,-1.4*a); for(int i=0;i<2;i++){ float k=max(0.0,1.0-length((v-L[i].xy)*R)/(L[i].z*max(R.x,R.y))); c=scr(L[i+2].rgb*k*L[i].w,c); }`),
};

// ---- from one clip to the next --------------------------------------------------
// `u` runs from 0 to 1, `s` is the same with a soft start and end, `A` and `N` are the old and the new picture.
const jn = (body, more = "") => LIB + `uniform sampler2D B,K; uniform float u,s; uniform vec4 L[12]; uniform int n;` + more + `
vec3 A(vec2 q){return texture(T,q).rgb;} vec3 N(vec2 q){return texture(B,q).rgb;}
bool in1(vec2 q){return q.x>=0.0&&q.x<=1.0&&q.y>=0.0&&q.y<=1.0;}
vec2 larger(vec2 q,float k,float w){ vec2 g=(q-0.5)*R; float co=cos(w),si=sin(w); g=vec2(co*g.x+si*g.y,-si*g.x+co*g.y)/k; return g/R+0.5; }
void main(){ vec3 c; ` + body + ` o=vec4(c,1.0); }`;
const DISC = `vec3 disc(sampler2D X,vec2 q,float r){ if(r<0.5) return texture(X,q).rgb; vec3 m=vec3(0.0); float l=max(0.0,log2(r)-2.0),w=0.0; for(int i=0;i<24;i++){ float k=(float(i)+0.5)/24.0,g=float(i)*2.39996,h=sqrt(k)*2.0,x=exp(-h*h*0.5); m+=textureLod(X,clamp(q+vec2(cos(g),sin(g))*h*r/R,0.0,1.0),l).rgb*x; w+=x; } return m/w; }`;
export const JOIN = {
  fade: jn(`c=mix(A(v),N(v),u);`),
  black: jn(`c=u<0.5?mix(A(v),vec3(0.0),u*2.0):mix(vec3(0.0),N(v),u*2.0-1.0);`),
  white: jn(`c=u<0.5?mix(A(v),vec3(1.0),u*2.0):mix(vec3(1.0),N(v),u*2.0-1.0);`),
  blur: jn(`float r=max(R.x,R.y)*0.035; c=mix(disc(T,v,r*ss(0.0,0.6,u)),disc(B,v,r*(1.0-ss(0.4,1.0,u))),ss(0.3,0.7,u));`, DISC),
  flash: jn(`float k=u<0.42?pow(u/0.42,3.0):pow(1.0-(u-0.42)/0.58,2.0); c=mix(clamp(ev(mix(A(v),N(v),ss(0.36,0.48,u)),1.6*k),0.0,1.0),vec3(1.0),min(1.0,k*1.05));`),
  burn: jn(`float e=sin(3.14159265*u); c=clamp(ev(mix(A(v),N(v),ss(0.35,0.65,u)),0.9*e),0.0,1.0); for(int i=0;i<3;i++){ vec3 h=i==0?vec3(1.0,0.42,0.08):i==1?vec3(1.0,0.72,0.25):vec3(0.95,0.16,0.1); vec3 l=i==0?vec3(-0.25+1.5*u,0.25,0.75):i==1?vec3(-0.05+1.2*u,0.8,0.6):vec3(1.15-1.1*u,0.4,0.5); float k=max(0.0,1.0-length((v-l.xy)*R)/(l.z*max(R.x,R.y))); c=scr(h*k*min(1.0,e*1.25),c); }`),
  slide: jn(`c=v.x>=1.0-s?N(v-vec2(1.0-s,0.0)):A(v);`),
  push: jn(`c=v.x>=1.0-s?N(v-vec2(1.0-s,0.0)):A(v+vec2(s,0.0));`),
  up: jn(`c=v.y>=1.0-s?N(v-vec2(0.0,1.0-s)):A(v+vec2(0.0,s));`),
  down: jn(`c=v.y<s?N(v+vec2(0.0,1.0-s)):A(v-vec2(0.0,s));`),
  pull: jn(`float e=1.0-s; c=v.x<e?A(v+vec2(s,0.0)):N(v)*(1.0-0.45*min(1.0,(1.0-s)*6.0)*clamp(1.0-(v.x-e)/0.06,0.0,1.0));`),
  whip: jn(`float w=u<0.5?16.0*pow(u,5.0):1.0-pow(-2.0*u+2.0,5.0)/2.0,f=u<0.5?pow(u*2.0,4.0):pow(2.0-u*2.0,4.0); c=vec3(0.0); float m=0.0; for(int i=-12;i<=12;i++){ float x=float(i)/12.0,k=exp(-x*x*2.0); vec2 q=vec2(clamp(v.x+x*0.14*f,0.0,1.0),v.y); c+=(q.x>=1.0-w?N(q-vec2(1.0-w,0.0)):A(q+vec2(w,0.0)))*k; m+=k; } c/=m;`),
  lift: jn(`float w=u<0.5?16.0*pow(u,5.0):1.0-pow(-2.0*u+2.0,5.0)/2.0,f=u<0.5?pow(u*2.0,4.0):pow(2.0-u*2.0,4.0); c=vec3(0.0); float m=0.0; for(int i=-12;i<=12;i++){ float x=float(i)/12.0,k=exp(-x*x*2.0); vec2 q=vec2(v.x,clamp(v.y+x*0.14*f,0.0,1.0)); c+=(q.y>=1.0-w?N(q-vec2(0.0,1.0-w)):A(q+vec2(0.0,w)))*k; m+=k; } c/=m;`),
  bounce: jn(`float x=u,g=7.5625,d=2.75,f; if(x<1.0/d)f=g*x*x; else if(x<2.0/d){x-=1.5/d;f=g*x*x+0.75;} else if(x<2.5/d){x-=2.25/d;f=g*x*x+0.9375;} else {x-=2.625/d;f=g*x*x+0.984375;} float e=1.0-f; c=v.y<1.0-e?N(v+vec2(0.0,e)):ev(A(v),-0.7*ss(0.0,0.4,u));`),
  wipe: jn(`float e=0.06,x=-e+(1.0+2.0*e)*s; c=mix(N(v),A(v),clamp((v.x-(x-e))/(2.0*e),0.0,1.0));`),
  circle: jn(`float r=length(R)*0.5*s*1.04,d=length((v-0.5)*R); c=mix(A(v),N(v),clamp((r+1.0-d)*0.5,0.0,1.0)*min(1.0,r*0.5));`),
  doors: jn(`float k=0.5*s; c=v.x<0.5-k?A(v+vec2(k,0.0)):v.x>0.5+k?A(v-vec2(k,0.0)):N(larger(v,1.12-0.12*s,0.0));`),
  split: jn(`float k=0.5*s; c=v.y<0.5-k?A(v+vec2(0.0,k)):v.y>0.5+k?A(v-vec2(0.0,k)):N(v);`),
  clock: jn(`vec2 g=(v-0.5)*R; float w=fract(atan(g.x,-g.y)/6.2831853); float e=0.0015; c=mix(N(v),A(v),s>=0.999?0.0:ss(s-e,s+e,w));`),
  mask: jn(`c=mix(A(v),N(v),texture(K,v).r);`),
  bars: jn(`float k=R.y*0.32,w=max(R.x,R.y)*0.1,al=w*4.0,x=-k+(R.x+2.0*k+al)*s,q=v.x*R.x-k*(0.5-v.y); if(q<x-al)c=N(v); else if(q<x){ int i=int((x-q)/w); c=i==0?vec3(0.42,0.275,0.898):i==1?vec3(1.0,0.31,0.545):i==2?vec3(1.0,0.831,0.231):vec3(0.125,0.788,0.627); } else c=A(v);`),
  zoom: jn(`c=mix(A(larger(v,1.0+s*0.9,0.0)),N(larger(v,1.25-s*0.25,0.0)),ss(0.25,0.75,u));`),
  spin: jn(`float k=length(R)/min(R.x,R.y); vec2 q=larger(v,1.0+(k-1.0)*ss(0.0,0.35,u),s*0.9),w=larger(v,1.0+(k-1.0)*(1.0-ss(0.65,1.0,u)),-(1.0-s)*0.9); c=mix(in1(q)?A(q):A(v),in1(w)?N(w):N(v),ss(0.35,0.65,u));`),
  pixel: jn(`float g=1.0+(min(R.x,R.y)*0.09-1.0)*(1.0-abs(2.0*u-1.0)); vec2 q=v; float l=0.0; if(g>1.5){ q=clamp(((floor((v-0.5)*R/g)+0.5)*g)/R+0.5,0.002,0.998); l=log2(g); } c=mix(textureLod(T,q,l).rgb,textureLod(B,q,l).rgb,ss(0.4,0.6,u));`),
  glitch: jn(`float d=0.02*min(R.x,R.y)/R.x*sin(3.14159265*u); c=L[11].x>0.5?vec3(N(v-vec2(d,0.0)).r,N(v).g,N(v+vec2(d,0.0)).b):vec3(A(v-vec2(d,0.0)).r,A(v).g,A(v+vec2(d,0.0)).b); for(int i=0;i<n;i++){ if(v.y>=L[i].x&&v.y<L[i].x+L[i].y){ vec2 q=vec2(clamp(v.x-L[i].z,0.0,1.0),v.y); c=L[i].w>0.5?N(q):A(q); } }`),
  page: jn(`float r=min(R.x,R.y)*0.12,pi=3.14159265; vec2 d=normalize(vec2(1.0,-0.42)),g=v*R-vec2(0.0,R.y); float far=R.x*d.x-R.y*d.y,k=dot(g,d)-(far+r*0.05-(far+r*1.3)*s); vec2 z=vec2(0.0,R.y); vec3 paper=vec3(0.957,0.945,0.918);
    if(k<0.0){ vec2 q=(g+d*(pi*r-2.0*k)+z)/R; c=in1(q)?mix(paper,A(q),0.12):A(v); }
    else if(k<r){ float w=asin(k/r),l=sqrt(1.0-k*k/(r*r)); vec2 q=(g+d*((pi-w)*r-k)+z)/R,q1=(g+d*(w*r-k)+z)/R; c=in1(q)?mix(paper,A(q),0.12)*(0.72+0.28*l):in1(q1)?A(q1)*(0.7+0.3*l):N(v); }
    else c=N(v)*(1.0-0.45*exp(-(k-r)/(r*0.45))*min(1.0,(1.0-s)*8.0));`),
  space: jn(`vec2 g=(v-0.5)*R; float far=R.x*2.2; c=vec3(0.047,0.047,0.063); float best=-1e9; for(int i=0;i<2;i++){ float w=L[i].x,out1=L[i].y; if(L[i].z<0.5) continue; float sn=sin(w),cs=cos(w),den=g.x*sn-far*cs; if(abs(den)<1e-4) continue; float x=(far*out1*sn-g.x*(far-out1*cs+out1))/den,z=-x*sn+out1*cs-out1; if(z>=far*0.98) continue; float y=g.y*(far-z)/far; if(abs(x)<=R.x*0.5&&abs(y)<=R.y*0.5&&z>best){ best=z; vec2 q=vec2(x,y)/R+0.5; c=ev(L[i].w<0.5?A(q):N(q),-1.3*abs(sn)); } }`),
};

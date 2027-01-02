/* ABCHICKEND DRAWING 웹판 - 움직이는 그림을 보여 준다(WebGL2).
   레이어의 작은 사본에서 일하므로 그림 자체는 건드리지 않고, 휴대폰에서도 따라온다. */
(function () {
  'use strict';
  var AB = window.AB = window.AB || {}, M = AB.M, R = AB.R, HEAD = '#version 300 es\nprecision highp float; precision highp int; precision highp sampler2D;\n';

  // ---------------------------------------------------------------- 칩에서 도는 프로그램
  // 그물의 점마다 지금 자리(now)와 그렸을 때 자리(rest)가 있다. 바람은 한쪽을 잡고 다른 쪽을 흔든다.
  var BENT_VS = HEAD + [
    'layout(location=0) in vec2 now; layout(location=1) in vec2 rest; uniform mat3 turn; uniform vec2 paper,from,size,low,high; uniform vec4 wave,area; out vec2 uv; out vec2 map;',
    'vec2 blown(vec2 p){ if(wave.w<.5) return p; vec2 d=vec2(cos(wave.z),sin(wave.z)),z=max(high-low,vec2(1.)),m=(low+high)*.5; float s=clamp(dot((p-m)/z,d)+.5,0.,1.),k=pow(s,1.5)*wave.y;',
    ' return p+vec2(-d.y,d.x)*k*(sin(wave.x-s*3.4)+.35*sin(wave.x*2.-s*6.+1.))-d*k*.22*(.5-cos(wave.x*2.-s*3.)*.5); }',
    'void main(){ vec2 q=area.xy+rest*area.zw,p=(turn*vec3(blown(area.xy+now*area.zw),1.)).xy; gl_Position=vec4(p/paper*2.-1.,0.,1.); uv=q/paper; map=(q-from)/size; }'
  ].join('\n');
  var WORN = [
    'in vec2 uv; in vec2 map; uniform sampler2D t,part,under,upper; uniform int limb,flags; uniform float seen; out vec4 o;',
    'vec4 at(vec2 p){ return textureLod(t,p,0.); }',
    // 그린 그대로 또렷하게: 점 열여섯 개로 사이를 채우고, 작게 보일 때는 아래 놓인 점들의 평균
    'vec4 crisp(vec2 uv){ vec2 z=vec2(textureSize(t,0)),x=dFdx(uv)*z,y=dFdy(uv)*z; if(any(lessThan(uv*z,vec2(-.5)))||any(greaterThan(uv*z,z+.5))) return vec4(0.); float n=max(length(x),length(y));',
    ' if(n>1.3){ int k=clamp(int(ceil(n)),2,6); vec4 c=vec4(0.); for(int i=0;i<k;i++) for(int j=0;j<k;j++) c+=at(uv+(x*((float(i)+.5)/float(k)-.5)+y*((float(j)+.5)/float(k)-.5))/z); return c/float(k*k); }',
    ' vec2 p=uv*z,g=floor(p-.5)+.5,f=p-g,a=f*(-.5+f*(1.-.5*f)),b=1.+f*f*(-2.5+1.5*f),c=f*(.5+f*(2.-1.5*f)),d=f*f*(-.5+.5*f),bc=b+c,m=(g+c/bc)/z,l=(g-1.)/z,h=(g+2.)/z;',
    ' vec4 r=at(m)*bc.x*bc.y+at(vec2(l.x,m.y))*a.x*bc.y+at(vec2(h.x,m.y))*d.x*bc.y+at(vec2(m.x,l.y))*bc.x*a.y+at(vec2(m.x,h.y))*bc.x*d.y+at(l)*a.x*a.y+at(vec2(h.x,l.y))*d.x*a.y+at(vec2(l.x,h.y))*a.x*d.y+at(h)*d.x*d.y;',
    ' r.a=clamp(r.a,0.,1.); r.rgb=clamp(r.rgb,0.,r.a); return r; }',
    // 이 부분이 여기에 보여 주는 것. 팔에 가려 있던 몸은 그 둘레의 색으로 이어진다.
    'vec4 worn(){ vec4 c=crisp(uv); if((flags&1)==0) return c; float k=smoothstep(.35,.65,texture(part,map).r); if(limb>5){ vec4 u=texture(upper,map); c=u/max(u.a,.01); }',
    ' if(limb==0||limb==3||limb==4){ vec4 u=texture(under,map); float m=smoothstep(.35,.65,u.a); if(m>0.) c=mix(c,u/max(u.a,.01),m); } return c*k; }'
  ].join('\n');
  var FLAKE_VS = HEAD + [
    'layout(location=0) in vec4 A; layout(location=1) in vec4 B; uniform vec2 paper; out vec2 uv; flat out float seen,kind,tint;',
    'void main(){ vec2 c=vec2((gl_VertexID&1)!=0?1.:-1.,(gl_VertexID&2)!=0?1.:-1.),d=c*A.zw; float s=sin(B.x),k=cos(B.x); vec2 p=A.xy+vec2(d.x*k-d.y*s,d.x*s+d.y*k); gl_Position=vec4(p/paper*2.-1.,0.,1.); uv=c; seen=B.y; kind=B.z; tint=B.w; }'
  ].join('\n');
  var FLAKE_FS = HEAD + [
    'in vec2 uv; flat in float seen,kind,tint; out vec4 o; vec3 hue(float h){ return clamp(abs(fract(h+vec3(0.,.667,.333))*6.-3.)-1.,0.,1.); } float sat(float x){ return clamp(x,0.,1.); }',
    'void main(){ vec2 p=uv; float t=tint,l=length(p),w=fwidth(l)+.001,a=0.,d=1.,line=0.; vec3 c=vec3(1.),rim=vec3(0.); int k=int(kind+.5);',
    ' if(k==0){ a=1.-smoothstep(.55,.98,l); c=mix(vec3(.80,.88,.97),vec3(1.),1.-smoothstep(.35,.8,l)); }',
    ' else if(k==1){ a=(1.-smoothstep(.4,1.,abs(p.x)))*smoothstep(-1.,.7,p.y)*(1.-smoothstep(.92,1.,p.y)); c=vec3(.72,.83,.95); }',
    ' else if(k==2){ float y=p.y*.95,h=.62*sqrt(max(0.,1.-y*y))*(.82-.3*y); d=abs(p.x)-h; if(y<-.62) d=max(d,.22-abs(p.x)-(y+.92)*.7); d=max(d,abs(y)-.94); c=mix(vec3(1.,.72,.80),vec3(1.,.90,.93),sat(.5-p.y*.7+t*.3)); rim=vec3(.86,.46,.58); line=.09; }',
    ' else if(k==3){ float y=p.y,h=.5*pow(sat(1.-y*y),.8)*(1.+.25*y); d=abs(p.x)-h; if(abs(p.x)<.045&&y>.6) d=min(d,y-.99); c=t<.35?vec3(.90,.40,.18):t<.7?vec3(.95,.66,.20):vec3(.78,.26,.20); if(abs(p.x)<.035||abs(fract((y-abs(p.x)*.9)*2.6)-.5)<.06) c*=.78; rim=c*.5; line=.08; }',
    ' else if(k==4){ vec2 h=vec2(abs(p.x)*1.06,-p.y*1.06+.12); float r=h.x*h.x+h.y*h.y-.45; d=r*r*r-h.x*h.x*h.y*h.y*h.y*1.15; d=d<0.?-pow(-d,.34):pow(d,.34); c=t<.5?vec3(.95,.36,.45):vec3(1.,.60,.72); if(length(p-vec2(-.34,-.30))<.14) c=mix(c,vec3(1.),.7); rim=c*.6; line=.16; }',
    ' else if(k==5){ vec2 q=abs(p); d=sqrt(q.x)+sqrt(q.y)-.97; c=mix(vec3(1.,.86,.36),vec3(1.),1.-smoothstep(0.,.4,l)); rim=vec3(.93,.68,.18); line=.13; }',
    ' else if(k==6){ float r=smoothstep(.62,.9,l)*(1.-smoothstep(.93-w,.93,l)); a=max(r*.85,(1.-smoothstep(0.,w,l-.92))*.12); c=mix(vec3(.60,.82,.97),vec3(.86,.72,.96),sat(.5+p.x*.5)); float g=1.-smoothstep(.10,.17,length((p-vec2(-.42,-.45))*vec2(1.,1.3))); a=max(a,g*.95); c=mix(c,vec3(1.),g); }',
    ' else if(k==7){ float g=exp(-l*l*5.)*(1.-smoothstep(.8,1.,l)); a=max(g*.75,1.-smoothstep(.10,.18,l)); c=mix(vec3(.98,.86,.30),vec3(1.,1.,.86),1.-smoothstep(.05,.22,l)); }',
    ' else { d=max(abs(p.x)-.62,abs(p.y)-.92); c=mix(vec3(1.),hue(floor(t*7.)/7.),.72); }',
    ' float e=fwidth(d)+.001; if(k>1&&k!=6&&k!=7){ a=1.-smoothstep(-e*.5,e*.5,d); if(line>0.) c=mix(c,rim,smoothstep(-line-e,-line*.5,d)*.85); } a*=seen; o=vec4(c*a,a); }'
  ].join('\n');
  // 이름은 shaders.js와 겹치면 안 된다(겹치면 다른 도구가 망가진다)
  Object.assign(AB.shaders, {jointed: [BENT_VS, HEAD + WORN + '\nvoid main(){ o=worn()*seen; }'],
    // 앞에 온 부분 뒤에 있는 것을 치운다. 자기 칠이 어차피 덮을 만큼은 두 번 치우지 않는다.
    punch: [BENT_VS, HEAD + WORN + '\nvoid main(){ float g=smoothstep(.35,.65,texture(part,map).g),a=worn().a*seen; o=vec4(0.,0.,0.,g>a?(g-a)/max(1.-a,.001):0.); }'], flake: [FLAKE_VS, FLAKE_FS]});

  // ---------------------------------------------------------------- 그물 하나를 칩에
  function still(gl, w, h, kind, data) { var t = gl.createTexture(), d = kind === 'rg8' ? [gl.RG8, gl.RG] : [gl.RGBA8, gl.RGBA]; gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, d[0], w, h, 0, d[1], gl.UNSIGNED_BYTE, data); [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]].forEach(function (p) { gl.texParameteri(gl.TEXTURE_2D, p[0], p[1]); }); return {t: t, f: null, w: w, h: h}; }
  function net(gl, now, rest, index) {
    var o = {vao: gl.createVertexArray(), now: gl.createBuffer(), rest: gl.createBuffer(), index: gl.createBuffer()}; gl.bindVertexArray(o.vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, o.now); gl.bufferData(gl.ARRAY_BUFFER, now, gl.DYNAMIC_DRAW); gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0); gl.bindBuffer(gl.ARRAY_BUFFER, o.rest); gl.bufferData(gl.ARRAY_BUFFER, rest, gl.STATIC_DRAW); gl.enableVertexAttribArray(1); gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, o.index); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW); gl.bindVertexArray(null); return o;
  }
  // r: 일꾼이 만든 그물, f: 그물을 만든 작은 그림의 자리(unit, x, y)
  function Body(gear, seat, r, f) {
    var gl = gear.gl, n = r.w * r.h * 2; this.gear = gear; this.seat = seat; this.hem = r.hem; this.groups = r.groups; this.from = [f.x, f.y]; this.size = [r.w * f.unit, r.h * f.unit]; this.net = net(gl, r.rest, r.rest, r.index); this.parts = []; for (var i = 0; i < r.layers; i++) this.parts.push(still(gl, r.w, r.h, 'rg8', r.parts.subarray(i * n, (i + 1) * n))); this.under = r.under ? still(gl, r.w, r.h, 'rgba8', r.under) : null; this.upper = r.upper ? still(gl, r.w, r.h, 'rgba8', r.upper) : null;
  }
  Body.prototype.close = function () { var g = this.gear, gl = g.gl, n = this.net; if (!n) return; this.net = null; this.parts.concat([this.under, this.upper]).forEach(function (x) { if (x) g.drop(x); }); gl.deleteVertexArray(n.vao); gl.deleteBuffer(n.now); gl.deleteBuffer(n.rest); gl.deleteBuffer(n.index); AB.figures.ask('drop', {seat: this.seat}).catch(function () { /* 이미 없다 */ }); };
  AB.Body = Body;

  // 관절이 없는 것은 고른 그물이면 된다: 바람이 불 만큼 촘촘하게
  function plain(gear) { if (gear.plain) return gear.plain; var n = 40, p = new Float32Array((n + 1) * (n + 1) * 2), l = new Uint32Array(n * n * 6), k = 0, x, y; for (y = 0; y <= n; y++) for (x = 0; x <= n; x++) { p[(y * (n + 1) + x) * 2] = x / n; p[(y * (n + 1) + x) * 2 + 1] = y / n; } for (y = 0; y < n; y++) for (x = 0; x < n; x++) { var a = y * (n + 1) + x; l.set([a, a + 1, a + n + 1, a + 1, a + n + 2, a + n + 1], k); k += 6; } return (gear.plain = net(gear.gl, p, p, l)); }
  // 레이어 하나를 어느 순간의 모습으로. o: {W, H(종이), box, body, corners, ways, over(지우지 않고 얹기)}
  AB.drawBent = function (gear, from, onto, o) {
    var gl = gear.gl, t = M.one(), seen = 1, wave = null, x = 0, y = 0, W = o.W, H = o.H, b = o.box || {x0: 0, y0: 0, x1: W, y1: H}, body = o.corners ? o.body : null; if (body && !body.net) return; if (!o.over) gear.wipe(onto); (o.ways || []).forEach(function (w) { t = M.mul(t, w.t); seen *= w.seen; if (w.wave) wave = w.wave; x += w.x; y += w.y; }); if (seen <= 0.002) return;
    var v = {t: from, paper: [W, H], low: [b.x0, b.y0], high: [b.x1, b.y1], wave: wave || [0, 0, 0, 0], seen: seen, limb: 5, flags: 0, from: [0, 0], size: [1, 1], area: body ? [0, 0, 1, 1] : wave ? [b.x0, b.y0, b.x1 - b.x0, b.y1 - b.y0] : [0, 0, W, H]}, n = body ? body.net : plain(gear);
    if (body) { gl.bindBuffer(gl.ARRAY_BUFFER, n.now); gl.bufferData(gl.ARRAY_BUFFER, o.corners, gl.DYNAMIC_DRAW); v.from = body.from; v.size = body.size; v.flags = 1; v.under = body.under; v.upper = body.upper; }
    function run(name, how, first, count) { gear.aim(onto); gear.how(how); gear.use(name, v); gl.bindVertexArray(n.vao); gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, first * 4); }
    // 한쪽으로 흘러 나간 것은 반대쪽에서 다시 들어온다
    (x ? [-1, 0, 1] : [0]).forEach(function (i) { (y ? [-1, 0, 1] : [0]).forEach(function (j) { var q = M.mul(t, M.move(x + i * W, y + j * H)); v.turn = [q[0], q[1], 0, q[2], q[3], 0, q[4], q[5], 1]; if (!body) { run('jointed', 1, 0, 9600); return; } body.groups.forEach(function (g, k) { v.limb = g[0]; v.part = body.parts[g[0]]; if (k) run('punch', 4, g[1], g[2]); run('jointed', 1, g[1], g[2]); }); }); }); gl.bindVertexArray(null);
  };

  // ---------------------------------------------------------------- 얼굴: 눈과 입의 작은 그림들이 번갈아 나온다
  // 누가 얼굴에 덧그렸으면 그대로 둔다(null).
  function flat(c, w, h) { var d = c.getContext('2d').getImageData(0, 0, w, h).data, o = new Uint8Array(d.length); for (var i = 0; i < d.length; i += 4) { var a = d[i + 3] / 255; o[i] = d[i] * a + 0.5; o[i + 1] = d[i + 1] * a + 0.5; o[i + 2] = d[i + 2] * a + 0.5; o[i + 3] = d[i + 3]; } return o; }
  function makeFace(gear, act, layer, m) {
    var k = AB.act.frame(act), A = AB.act; if (!A.hasFace(act) || !(act.blinks || act.talks)) return Promise.resolve(null); var lives = []; (act.blinks ? [false, true] : [false]).forEach(function (s) { (act.talks ? [0, 1, 2] : [0]).forEach(function (n) { lives.push({doll: act.doll, shut: s, mouth: n, talks: act.talks}); }); });
    return Promise.all([AB.figures.info(act.doll), AB.figures.draw([{doll: act.doll}].concat(lives))]).then(function (r) {
      var info = r[0], l = r[1], ways = [k]; function rest(p) { var j = info.joints.find(function (j) { return j[0] === p; }); return j && M.at(k, j[1], j[2]); } function now(p) { return act.joints.find(function (j) { return j.part === p; }); } var n = rest(1), h = rest(2), a = now(1), b = now(2);
      // 자세를 바꾼 인물의 머리는 다른 곳에 있지만, 눌리거나 늘어나지는 않았다
      if (n && h && a && b && Math.hypot(n.x - a.x, n.y - a.y) + Math.hypot(h.x - b.x, h.y - b.y) > Math.hypot(h.x - n.x, h.y - n.y) * 0.02) ways.unshift(M.mul(M.mul(M.mul(k, M.move(-n.x, -n.y)), M.turn(Math.atan2(b.y - a.y, b.x - a.x) - Math.atan2(h.y - n.y, h.x - n.x))), M.move(a.x, a.y)));
      for (var i = 0; i < ways.length; i++) { var f = attempt(M.mul(ways[i], m)); if (f) return f; } return null;
      function attempt(f) {
        var c = [[0, 0], [1, 0], [0, 1], [1, 1]].map(function (p) { return M.at(f, info.face[0] + p[0] * info.face[2], info.face[1] + p[1] * info.face[3]); }), xs = c.map(function (p) { return p.x; }), ys = c.map(function (p) { return p.y; }), q = {x0: Math.max(0, Math.floor(Math.min.apply(0, xs))), y0: Math.max(0, Math.floor(Math.min.apply(0, ys))), x1: Math.min(layer.w, Math.ceil(Math.max.apply(0, xs))), y1: Math.min(layer.h, Math.ceil(Math.max.apply(0, ys)))}, w = q.x1 - q.x0, z = q.y1 - q.y0; if (w < 7 || z < 7) return null;
        var was = gear.read(layer, q), v = document.createElement('canvas'), g; v.width = w; v.height = z; g = v.getContext('2d', {willReadFrequently: true}); function draw(s) { g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, w, z); g.save(); g.setTransform(f[0], f[1], f[2], f[3], f[4] - q.x0, f[5] - q.y0); AB.figures.paint(g, s); g.restore(); return flat(v, w, z); }
        var base = draw(l[0]), far = 0, i, e; for (i = 0; i < base.length; i += 4) if (Math.max(Math.abs(was[i] - base[i]), Math.abs(was[i + 1] - base[i + 1]), Math.abs(was[i + 2] - base[i + 2]), Math.abs(was[i + 3] - base[i + 3])) > 90) far++; if (far * 100 >= base.length) return null;
        var o = {r: q, now: '', all: {}}; lives.forEach(function (s, n) {
          var d = draw(l[n + 1]), t = new Uint8Array(was), on = new Uint8Array(w * z), i, x, y; for (i = 0; i < w * z; i++) { e = i * 4; if (Math.abs(d[e] - base[e]) > 8 || Math.abs(d[e + 1] - base[e + 1]) > 8 || Math.abs(d[e + 2] - base[e + 2]) > 8 || Math.abs(d[e + 3] - base[e + 3]) > 8) { x = i % w; y = (i - x) / w; for (var b = Math.max(0, y - 2); b <= Math.min(z - 1, y + 2); b++) for (var a = Math.max(0, x - 2); a <= Math.min(w - 1, x + 2); a++) on[b * w + a] = 1; } }
          for (i = 0; i < w * z; i++) if (on[i]) for (e = i * 4; e < i * 4 + 4; e++) t[e] = d[e]; o.all[(s.shut ? 1 : 0) + '' + s.mouth] = t; }); return o;
      }
    });
  }

  // ---------------------------------------------------------------- 보여 주기
  // 한 장씩 그린 애니메이션은 지금 장만 담은 레이어 하나처럼 다룬다
  var REEL = 'reel';
  // o: {long: 긴 쪽의 점, bodies: {움직이는 것의 id: Body}, only: 이것만(자세를 잡을 때), clear: 종이 없이}
  function Show(easel, o) {
    var a = easel.art, e = easel.engine, g = this.gear = easel.gear, self = this, k = Math.min(1, o.long / Math.max(a.width, a.height)), w = Math.max(8, Math.floor(a.width * k / 2) * 2), h = Math.max(8, Math.floor(a.height * k / 2) * 2), m = this.scale = M.size(w / a.width, h / a.height);
    this.W = a.width; this.H = a.height; this.length = o.only ? a.loop || 3 : easel.span(); this.fall = o.only ? null : a.fall; this.lens = o.only ? null : a.lens; this.engine = new AB.Engine(g, w, h); this.players = []; this.made = []; this.easel = easel; this.clear = !!o.clear; this.plan = o.only ? null : easel.reelPlan(); this.at = -1; if (this.plan && this.plan.ids.length < 2) this.plan = null;
    var l = [], bags = [], acts = o.only ? [o.only] : easel.moving(), reel = this.plan && easel.reel;
    // 움직이는 캐릭터가 없으면 장마다 그림 전체를 그대로 합친다(겹치기 방식까지 똑같다)
    if (this.plan && !acts.length) { this.exact = true; this.base = g.picture(w, h); this.made.push(this.base); this.ready = Promise.resolve(); return; }
    // 보이는 것만. 레이어의 마스크는 작은 사본에 녹여 두어, 움직일 때 함께 움직인다. 아무 일도 하지 않는 폴더는 풀어 둔다.
    (function look(list, into) { var base = true, any = false; list.forEach(function (n) { var s = n.sheet || n.folder, on = s.shown && s.opacity > 0 && (!s.clip || base), k; if (n.folder === reel && reel && on) { base = true; any = true; l.push({id: REEL, shown: true, opacity: s.opacity, blend: Math.max(0, s.blend), clip: false, folder: into}); return; } if (n.folder && on) { k = !s.clip && s.blend < 0 && s.opacity >= 1 && (!s.veil || s.veilOff) && !list.some(function (x) { return (x.sheet || x.folder).clip; }) ? into : s.id; on = look(n.kids, k); if (on && k !== into) bags.push({id: s.id, shown: true, opacity: s.opacity, blend: s.blend, clip: s.clip, folder: into, veil: s.veilOff ? undefined : s.veil}); } if (!s.clip) base = on; if (!on) return; any = true; if (n.sheet) l.push({id: s.id, shown: true, opacity: s.opacity, blend: s.blend, clip: s.clip, folder: into, veil: s.veilOff ? undefined : s.veil}); }); return any; })(AB.layerTree(a.sheets, a.folders), undefined);
    l.forEach(function (s) { self.engine.make(s.id); if (s.id === REEL) return; var x = self.engine.sheets.get(s.id); g.paste(e.sheets.get(s.id), x, m, 0); if (s.veil) g.paste(e.sheets.get(s.veil), x, m, 4); delete s.veil; }); bags.forEach(function (f) { if (!f.veil) return; self.engine.make(f.veil); g.paste(e.sheets.get(f.veil), self.engine.sheets.get(f.veil), m, 0); });
    this.art = {paper: a.paper, paperShown: a.paperShown && !o.clear, sheets: l, folders: bags}; var live = {}; if (this.plan) live[REEL] = 1; acts.forEach(function (x) { x.sheets.forEach(function (i) { live[i] = 1; }); }); this.flatten(live);
    this.players = acts.map(function (x) { var l = x.sheets.filter(function (i) { return self.engine.sheets.has(i); }), f = easel.figure(l); if (!l.length) return null; return {act: x, body: (o.bodies || {})[x.id] || null, box: f ? f.box : {x0: 0, y0: 0, x1: self.W, y1: self.H}, face: null, layers: l.map(function (i) { var p = g.picture(w, h); self.made.push(p); g.copy(self.engine.sheets.get(i), p); return {from: p, onto: self.engine.sheets.get(i)}; })}; }).filter(Boolean);
    // 얼굴은 다 되는 대로 들어온다. 관절이 하나씩인 것은 이어서 움직이므로 보이기 전에 한 바퀴를 돈다.
    this.ready = Promise.all(this.players.map(function (p) { return makeFace(g, p.act, p.layers[0].from, m).then(function (f) { p.face = f; }, function (e) { console.error(e); }); })).then(function () {
      var l = self.players.filter(function (p) { return p.body && !AB.act.person(p.act); }), r = Promise.resolve(); if (l.length && !o.only) for (var i = 0; i < 12; i++) (function (i) { r = r.then(function () { return AB.figures.ask('frame', {u: i / 12, seats: l.map(function (p) { return {seat: p.body.seat, rounds: 6, fresh: !i}; })}); }); })(i); return r; });
  }
  Show.prototype = {
    // 움직이는 것의 아래와 위에 가만히 있는 레이어들은 한 장으로 합친다
    flatten: function (live) {
      var art = this.art, l = art.sheets, self = this, e = this.engine, g = this.gear, low = -1, high = -1; function moves(i) { if (live[l[i].id]) return true; if (!l[i].clip) return false; var n = AB.baseOf(art, i); return n >= 0 && !!live[l[n].id]; } function root(i) { return AB.foldersAround(art, l[i].folder)[0] || l[i]; } function start(i) { var r = root(i); while (i > 0 && root(i - 1) === r) i--; return i; } function past(i) { var r = root(i); while (i < l.length && root(i) === r) i++; return i; } l.forEach(function (s, i) { if (moves(i)) { if (low < 0) low = i; high = i; } });
      function one(a, b, paper) { var part = l.slice(a, b), s = {id: 'one' + a, shown: true, opacity: 1, blend: 0, clip: false}; e.touch(e.box()); e.compose({paper: art.paper, paperShown: paper && art.paperShown, sheets: part, folders: art.folders}, null); e.make(s.id); g.copy(e.whole, e.sheets.get(s.id)); part.forEach(function (x) { e.remove(x.id); }); return s; }
      if (low < 0) { if (l.length > 1) { this.art.sheets = [one(0, l.length, true)]; this.art.paperShown = false; } return; } low = start(low); while (low > 0 && root(low).clip) low = start(low - 1); var over = past(high); while (over < l.length && root(over).clip) over = past(over); if (l.length - over > 1 && l.slice(over).every(function (s) { return !s.blend && !(root(l.indexOf(s)).blend > 0); })) l.splice(over, l.length - over, one(over, l.length, false)); if (low > 0) { l.splice(0, low, one(0, low, true)); this.art.paperShown = false; }
    },
    // 지금 장을 펼친다. 장이 그대로면 false
    turn: function (u) {
      var p = this.plan, k = this.easel, e = k.engine, g = this.gear, i = p.ticks[Math.floor(u * this.length * p.fps + 1e-3) % p.ticks.length], o; if (i === this.at) return false; this.at = i; e.touch(e.box());
      if (this.exact) { e.compose(k.artAt(p.ids[i], this.clear), null); g.paste(e.whole, this.base, this.scale, 0); } else { o = k.insideFrame({id: p.ids[i]}); e.compose({paperShown: false, sheets: o.sheets, folders: o.folders}, null); g.paste(e.whole, this.engine.sheets.get(REEL), this.scale, 0); }
      e.touch(e.box()); k.tell('frame', i); return true;
    },
    // 한 바퀴의 u(0…1)일 때 모습을 그린다
    frame: function (u) {
      var self = this, l = this.players.filter(function (p) { return p.body && AB.act.bends(p.act); }); return (l.length ? AB.figures.ask('frame', {u: u, seats: l.map(function (p) { return {seat: p.body.seat, rounds: AB.act.person(p.act) ? 4 : 6}; })}) : Promise.resolve([])).then(function (r) { if (self.closed) return; var c = {}; l.forEach(function (p, i) { if (r[i] && r[i].length) c[p.act.id] = r[i]; }); self.draw(u, c); });
    },
    // corners: {움직이는 것의 id: 그물의 점들}
    draw: function (u, corners) {
      var g = this.gear, e = this.engine, W = this.W, H = this.H, self = this; if (this.closed || g.gl.isContextLost()) return; var fresh = this.plan && this.turn(u || 0);
      if (this.exact) { if (!fresh && !this.fall && !this.lens) return; g.copy(this.base, e.whole); this.air(u); return; }
      this.players.forEach(function (p) {
        var f = p.face; if (f && u !== null) { var s = AB.act.life(p.act, u, self.length), n = (s.shut ? 1 : 0) + '' + s.mouth; if (n !== f.now && f.all[n]) { f.now = n; g.write(p.layers[0].from, f.r, f.all[n]); } }
        var ways = u === null ? [] : p.act.moves.map(function (m) { return AB.act.way(m, u, p.box, W, H); }); p.layers.forEach(function (l) { AB.drawBent(g, l.from, l.onto, {W: W, H: H, box: p.box, body: p.body, corners: corners[p.act.id], ways: ways}); }); });
      e.touch(e.box()); e.compose(this.art, null); if (u !== null) this.air(u);
    },
    // 그림 위에 날리는 것과 카메라
    air: function (u) {
      var g = this.gear, e = this.engine, W = this.W, H = this.H; if (this.fall) this.strew(AB.flakes(this.fall, u, this.length, W, H)); if (this.lens) { var x = this.plate || (this.plate = g.picture(e.w, e.h)); g.copy(e.whole, x); AB.drawBent(g, x, e.whole, {W: W, H: H, ways: [{t: AB.lensWay(this.lens, u, this.length, W, H), seen: 1, x: 0, y: 0}]}); }
    },
    strew: function (d) { var g = this.gear, gl = g.gl, n = d.length / 8, b = this.flakes; if (!n) return; if (!b) { b = this.flakes = {vao: gl.createVertexArray(), b: gl.createBuffer()}; gl.bindVertexArray(b.vao); gl.bindBuffer(gl.ARRAY_BUFFER, b.b); [0, 1].forEach(function (i) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 4, gl.FLOAT, false, 32, i * 16); gl.vertexAttribDivisor(i, 1); }); } g.aim(this.engine.whole); g.how(1); g.use('flake', {paper: [this.W, this.H]}); gl.bindVertexArray(b.vao); gl.bindBuffer(gl.ARRAY_BUFFER, b.b); gl.bufferData(gl.ARRAY_BUFFER, d, gl.STREAM_DRAW); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n); gl.bindVertexArray(null); },
    close: function () { if (this.closed) return; this.closed = true; var g = this.gear, gl = g.gl; this.engine.close(); if (this.plan) this.easel.tell('frame', -1); this.made.forEach(function (x) { g.drop(x); }); if (this.plate) g.drop(this.plate); if (this.flakes) { gl.deleteVertexArray(this.flakes.vao); gl.deleteBuffer(this.flakes.b); } }
  };
  AB.Show = Show; void R;
})();

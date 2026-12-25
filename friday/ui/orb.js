// Friday's orb. Everything is drawn as one brightness value and coloured at the
// very end on a single blue -> cyan -> white ramp, so no other hue can appear.
(() => {
  const canvas = document.getElementById("orb");
  const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false });
  if (!gl) { window.orb = { set() {}, level() {}, lift() {}, wake() {} }; return; }
  const halfFloat = !!gl.getExtension("EXT_color_buffer_float") || !!gl.getExtension("EXT_color_buffer_half_float");

  const NOISE = `
  vec3 hash3(vec3 p){ p=vec3(dot(p,vec3(127.1,311.7,74.7)),dot(p,vec3(269.5,183.3,246.1)),dot(p,vec3(113.5,271.9,124.6)));
    return fract(sin(p)*43758.5453); }
  float noise(vec3 p){ vec3 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
    #define H(o) hash3(i+o).x
    return mix(mix(mix(H(vec3(0,0,0)),H(vec3(1,0,0)),f.x),mix(H(vec3(0,1,0)),H(vec3(1,1,0)),f.x),f.y),
               mix(mix(H(vec3(0,0,1)),H(vec3(1,0,1)),f.x),mix(H(vec3(0,1,1)),H(vec3(1,1,1)),f.x),f.y),f.z); }
  // Distances to the nearest and second nearest cell centre.
  vec2 cells(vec3 p){ vec3 i=floor(p),f=fract(p); vec2 d=vec2(9.);
    for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)for(int z=-1;z<=1;z++){ vec3 g=vec3(x,y,z);
      vec3 r=g+hash3(i+g)-f; float q=dot(r,r); if(q<d.x){d.y=d.x;d.x=q;}else if(q<d.y)d.y=q; }
    return sqrt(d); }`;
  const VIEW = `
  uniform float uPhase,uTime,uVoice,uPulse,uScale; uniform vec2 uAspect,uDrift; uniform mat3 uRot;
  vec4 view(vec3 p){ float z=4.2-p.z; return vec4((p.xy*uScale*4.2/z+uDrift)*uAspect,0.,1.); }`;

  const SHELL_V = `#version 300 es
  precision highp float; in vec3 aPos; uniform float uRadius,uSeed,uBump; out vec3 vP,vDir; ${NOISE} ${VIEW}
  void main(){ vec3 d=aPos; float slow=uPhase*.10;
    vec2 c=cells(d*1.75+uSeed+vec3(0.,slow,slow*.6));
    float bulge=.52-c.x;                                   // rounded lumps with creases between
    float ridge=abs(noise(d*3.4+uSeed*2.+slow)*2.-1.)+.5*abs(noise(d*8.+uSeed-slow)*2.-1.);  // sharp folds
    float ripple=noise(d*5.+uSeed-uTime*1.4)-.5;
    float r=uRadius*(1.+uBump*bulge+.13*(ridge-.6)+ripple*(.035+.22*uVoice)+.07*uPulse);
    vDir=d; vP=uRot*(d*r); gl_Position=view(vP); }`;
  const SHELL_F = `#version 300 es
  precision highp float; in vec3 vP,vDir; uniform float uSeed,uGain,uPhase,uVoice,uPulse; out float o; ${NOISE}
  void main(){ vec3 n=normalize(cross(dFdx(vP),dFdy(vP))); vec3 v=normalize(vec3(0,0,4.2)-vP);
    float facing=abs(dot(n,v)); float rim=pow(1.-facing,3.2);
    vec3 d=normalize(vDir); vec3 q=d*3.1+uSeed*1.7+uPhase*.05; q+=.35*(noise(d*6.+uSeed)-.5);
    vec2 c=cells(q); float edge=c.y-c.x;
    float crack=smoothstep(.055,.0,edge)*smoothstep(.35,.75,noise(d*2.6+uSeed+uPhase*.12));
    float hatch=pow(.5+.5*sin(dot(d,vec3(61.,97.,38.))+9.*noise(d*4.+uSeed)),8.)*smoothstep(.52,.8,noise(d*3.3-uSeed));
    float patchy=.10+1.5*pow(noise(d*2.1+uSeed+vec3(uPhase*.16)),2.5);
    float hot=smoothstep(.50,.80,noise(d*1.5-uPhase*.14+uSeed*2.)); hot*=hot;
    o=uGain*(rim*(1.4*patchy+7.*hot)+crack*(.35+3.*hot)+hatch*(.10+1.3*hot)+.006)*(1.+1.3*uVoice+.8*uPulse); }`;

  const CORE_V = `#version 300 es
  precision highp float; in vec3 aPos; out vec2 vUV; ${VIEW}
  void main(){ vUV=aPos.xy*1.5; gl_Position=vec4((vUV*uScale+uDrift)*uAspect,0.,1.); }`;
  const CORE_F = `#version 300 es
  precision highp float; in vec2 vUV; uniform float uPhase,uTime,uVoice,uPulse,uThink; out float o; ${NOISE}
  void main(){ float r=length(vUV); vec2 u=vUV/max(r,1e-4); float power=1.+1.5*uVoice+1.2*uPulse+.35*uThink;
    float rays=0.; for(int i=0;i<3;i++){ float k=5.+float(i)*6.; rays+=pow(noise(vec3(u*k,uPhase*.35+float(i)*7.+r*.6)),7.+float(i)*2.)*3.; }
    float cloud=noise(vec3(vUV*3.2,uPhase*.3))*noise(vec3(vUV*7.5,-uPhase*.25+4.));
    float shard=pow(noise(vec3(vUV*vec2(9.,5.),uPhase*.4)),4.)*3.;
    float I=.022/(r*r+.004)+rays*exp(-r*3.6)*1.5+cloud*exp(-r*3.4)*(1.2+5.*shard);
    float ring=uPulse*exp(-pow((r-.95-.25*uPulse)*14.,2.))*.35;
    o=(I*power+ring)*smoothstep(1.5,.7,r); }`;

  const BOLT_V = `#version 300 es
  precision highp float; in vec4 aBolt; in vec3 aDir; out float vI; ${NOISE} ${VIEW}
  uniform float uThink;
  void main(){ float s=aBolt.x,seed=aBolt.y; float t=uPhase*.5+seed*20.; float slot=floor(t*.8);
    vec3 d=normalize(aDir+.35*(hash3(vec3(seed,slot,2.))-.5));
    vec3 w=vec3(noise(vec3(s*7.,seed*91.,t)),noise(vec3(s*7.+30.,seed*91.,t)),noise(vec3(s*7.+60.,seed*91.,t)))-.5;
    vec3 w2=hash3(vec3(floor(s*22.),seed*53.,slot))-.5;
    vec3 p=d*s*(.95+.12*uVoice)+(w*.42+w2*.05)*s;
    float life=smoothstep(0.,.12,fract(t*.8))*smoothstep(1.,.45,fract(t*.8));
    vI=life*(1.15-s)*(.35+aBolt.z)*(1.+2.2*uVoice+1.2*uPulse+uThink); gl_Position=view(uRot*p); }`;
  const LINE_F = `#version 300 es
  precision highp float; in float vI; out float o; void main(){ o=vI; }`;

  // Streaks orbiting outside the shell. Each is a line from where it is to where it just was.
  const DUST_V = `#version 300 es
  precision highp float; in vec4 aDust; in vec3 aAxis; in float aEnd; out float vI; ${NOISE} ${VIEW}
  uniform float uThink;
  void main(){ float speed=.10+.22*aDust.w; float a=aDust.x+uPhase*speed-aEnd*(.012+.05*aDust.w*aDust.w);
    vec3 n=normalize(aAxis); vec3 u=normalize(cross(n,vec3(.31,.87,.23))); vec3 v=cross(n,u);
    float r=aDust.y+.07*sin(uPhase*.4+aDust.w*40.)+.25*uVoice*aDust.w-.10*uThink;
    vec3 p=(u*cos(a)+v*sin(a))*r+n*aDust.z;
    p+=.10*(vec3(noise(p*2.5+uPhase*.1),noise(p*2.5+9.),noise(p*2.5+17.))-.5);
    float clump=smoothstep(.42,.75,noise(vec3(cos(a),sin(a),n.x*3.)*1.9+n*5.));
    float tw=.45+.55*sin(uTime*(1.+5.*aDust.w)+aDust.x*37.);
    vI=(.10+4.5*clump*clump)*tw*tw*(.35+aDust.w)*(1.-aEnd*.75)*(1.+uVoice)*smoothstep(2.7,1.5,r); gl_Position=view(p); }`;

  const QUAD_V = `#version 300 es
  in vec3 aPos; out vec2 vUV; void main(){ vUV=aPos.xy*.5+.5; gl_Position=vec4(aPos.xy,0.,1.); }`;
  const BLUR_F = `#version 300 es
  precision highp float; in vec2 vUV; uniform sampler2D uTex; uniform vec2 uStep; out float o;
  void main(){ float s=0.,w=0.; for(int i=-6;i<=6;i++){ float g=exp(-float(i*i)/14.); s+=g*min(texture(uTex,vUV+uStep*float(i)).r,12.); w+=g; } o=s/w; }`;
  const FINAL_F = `#version 300 es
  precision highp float; in vec2 vUV; uniform sampler2D uTex,uB1,uB2; uniform float uCorner; out vec4 o;
  void main(){ float I=texture(uTex,vUV).r+.55*texture(uB1,vUV).r+.5*texture(uB2,vUV).r;
    float edge=smoothstep(1.,.62,length(vUV*2.-1.));
    I*=mix(mix(.12,1.,smoothstep(.12,.30,vUV.y)),edge,uCorner); // quiet behind the text
    vec3 c=1.-exp(-vec3(.30*I*I/(I+2.5),.86*I,1.5*I)); c*=.35+.65*c;
    o=vec4(c,mix(1.,max(c.g,c.b),uCorner)); }`   // in the corner, only the light itself covers what is behind;

  function program(v, f) {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    ["aPos", "aBolt", "aDir", "aDust", "aAxis", "aEnd"].forEach((n, i) => gl.bindAttribLocation(p, i, n));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
      const name = gl.getActiveUniform(p, i).name; u[name] = gl.getUniformLocation(p, name);
    }
    return { p, u };
  }
  function mesh(mode, count, attrs, index) {
    const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    for (const [loc, size, data] of attrs) {
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
      gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, size, gl.FLOAT, false, 0, 0);
    }
    if (index) { gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(index), gl.STATIC_DRAW); }
    gl.bindVertexArray(null);
    return () => { gl.bindVertexArray(vao); index ? gl.drawElements(mode, count, gl.UNSIGNED_INT, 0) : gl.drawArrays(mode, 0, count); };
  }

  let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const dir = () => { const z = rnd() * 2 - 1, a = rnd() * 6.2832, s = Math.sqrt(1 - z * z); return [s * Math.cos(a), s * Math.sin(a), z]; };

  function sphere(levels) {
    const g = (1 + Math.sqrt(5)) / 2, norm = v => { const l = Math.hypot(...v); return v.map(x => x / l); };
    const pts = [[-1,g,0],[1,g,0],[-1,-g,0],[1,-g,0],[0,-1,g],[0,1,g],[0,-1,-g],[0,1,-g],[g,0,-1],[g,0,1],[-g,0,-1],[-g,0,1]].map(norm);
    let tris = [[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]];
    for (let l = 0; l < levels; l++) {
      const seen = new Map(), mid = (a, b) => { const k = a < b ? a * 1e6 + b : b * 1e6 + a;
        if (!seen.has(k)) { seen.set(k, pts.length); pts.push(norm(pts[a].map((x, i) => x + pts[b][i]))); } return seen.get(k); };
      tris = tris.flatMap(([a, b, c]) => { const x = mid(a, b), y = mid(b, c), z = mid(c, a); return [[a,x,z],[b,y,x],[c,z,y],[x,y,z]]; });
    }
    return mesh(gl.TRIANGLES, tris.length * 3, [[0, 3, pts.flat()]], tris.flat());
  }
  function bolts(count, steps) {
    const a = [], d = [];
    for (let i = 0; i < count; i++) { const v = dir(), s = rnd(), b = rnd();
      for (let k = 0; k < steps; k++) for (const e of [k, k + 1]) { a.push(e / steps, s, b * b, 0); d.push(...v); } }
    return mesh(gl.LINES, a.length / 4, [[1, 4, a], [2, 3, d]]);
  }
  function dust(count) {
    const streams = Array.from({ length: 9 }, () => ({ axis: dir(), r: 1.25 + rnd() * .8, w: .05 + rnd() * .22 }));
    const a = [], n = [], e = [];
    for (let i = 0; i < count; i++) { const s = streams[Math.floor(rnd() * streams.length)], g = () => (rnd() + rnd() + rnd() - 1.5) * 1.4;
      const v = [rnd() * 6.2832, s.r + g() * .22, g() * s.w, rnd()], ax = s.axis.map(x => x + g() * .05);
      for (const end of [0, 1]) { a.push(...v); n.push(...ax); e.push(end); } }
    return mesh(gl.LINES, e.length, [[3, 4, a], [4, 3, n], [5, 1, e]]);
  }

  const P = { shell: program(SHELL_V, SHELL_F), core: program(CORE_V, CORE_F), bolt: program(BOLT_V, LINE_F),
    dust: program(DUST_V, LINE_F), blur: program(QUAD_V, BLUR_F), final: program(QUAD_V, FINAL_F) };
  const quad = mesh(gl.TRIANGLES, 6, [[0, 3, [-1,-1,0, 1,-1,0, 1,1,0, -1,-1,0, 1,1,0, -1,1,0]]]);
  const ball = sphere(5), lightning = bolts(110, 26), streaks = dust(9000);

  let targets = [], W = 0, H = 0;
  function target(w, h) {
    const t = gl.createTexture(), f = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, t);
    halfFloat ? gl.texImage2D(gl.TEXTURE_2D, 0, gl.R16F, w, h, 0, gl.RED, gl.HALF_FLOAT, null)
              : gl.texImage2D(gl.TEXTURE_2D, 0, gl.R8, w, h, 0, gl.RED, gl.UNSIGNED_BYTE, null);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    return { t, f, w, h };
  }
  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5), w = Math.max(2, Math.round(canvas.clientWidth * dpr)), h = Math.max(2, Math.round(canvas.clientHeight * dpr));
    if (w === W && h === H) return;
    W = canvas.width = w; H = canvas.height = h;
    targets.forEach(x => { gl.deleteTexture(x.t); gl.deleteFramebuffer(x.f); });
    const q = (d) => target(Math.max(2, W / d | 0), Math.max(2, H / d | 0));
    targets = [target(W, H), q(3), q(3), q(10), q(10)];
  }
  const into = (t) => { gl.bindFramebuffer(gl.FRAMEBUFFER, t ? t.f : null); gl.viewport(0, 0, t ? t.w : W, t ? t.h : H); };
  const bind = (unit, t, loc) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t.t); gl.uniform1i(loc, unit); };
  function blur(src, a, b) {
    gl.useProgram(P.blur.p);
    for (const [from, to, step] of [[src, a, [1 / a.w, 0]], [a, b, [0, 1 / a.h]]]) { into(to); bind(0, from, P.blur.u.uTex); gl.uniform2fv(P.blur.u.uStep, step); quad(); }
  }

  // Smoothed animation state. mode: idle | listening | thinking | speaking
  const s = { mode: "idle", level: 0, voice: 0, pulse: 0, think: 0, phase: 40, time: 0, lift: .06, liftTo: .06 };
  const ease = (from, to, dt, rate) => from + (to - from) * (1 - Math.exp(-dt * rate));

  function step(dt) {
    const hear = s.mode === "listening", talk = s.mode === "speaking";
    s.voice = ease(s.voice, hear ? .10 + .9 * s.level : 0, dt, hear ? 14 : 4);
    s.pulse = ease(s.pulse, talk ? s.level : 0, dt, 12);
    s.lift = ease(s.lift, s.liftTo, dt, 3);
    s.think = ease(s.think, s.mode === "thinking" ? 1 : 0, dt, 3);
    s.phase += dt * (1 + 1.2 * s.voice + 5 * s.think + .8 * s.pulse); s.time += dt;
  }
  function render() {
    resize();
    const corner = document.documentElement.classList.contains("corner"), t = s.time, a = s.phase * .09, b = .35 + .12 * Math.sin(t * .13);
    const ca = Math.cos(a), sa = Math.sin(a), cb = Math.cos(b), sb = Math.sin(b), m = Math.min(W, H);
    const rot = [ca, sa * sb, -sa * cb, 0, cb, sb, sa, -ca * sb, ca * cb];
    const scale = (corner ? .60 : .47) * (1 + .012 * Math.sin(t * .9) + .05 * s.pulse), drift = corner ? 0 : .025;
    const common = (p) => { gl.useProgram(p.p); const u = p.u;
      for (const [k, v] of [["uPhase", s.phase], ["uTime", t], ["uVoice", s.voice], ["uPulse", s.pulse], ["uThink", s.think], ["uScale", scale]]) if (u[k]) gl.uniform1f(u[k], v);
      if (u.uAspect) gl.uniform2f(u.uAspect, m / W, m / H);
      if (u.uDrift) gl.uniform2f(u.uDrift, drift * Math.sin(t * .31), drift * Math.sin(t * .43 + 1) + (corner ? 0 : s.lift));
      if (u.uRot) gl.uniformMatrix3fv(u.uRot, false, rot); return u; };
    into(targets[0]); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    let u = common(P.shell);
    for (const [r, sd, gain, bump] of [[1, 1.3, 1, .20], [.95, 8.1, .55, .26], [.74, 4.4, .10, .34]]) {
      gl.uniform1f(u.uRadius, r); gl.uniform1f(u.uSeed, sd); gl.uniform1f(u.uGain, gain * .62); gl.uniform1f(u.uBump, bump); ball(); }
    common(P.core); quad();
    common(P.bolt); lightning();
    common(P.dust); streaks();
    gl.disable(gl.BLEND);
    blur(targets[0], targets[1], targets[2]); blur(targets[2], targets[3], targets[4]);
    into(null); gl.useProgram(P.final.p); bind(0, targets[0], P.final.u.uTex); bind(1, targets[2], P.final.u.uB1); bind(2, targets[4], P.final.u.uB2);
    gl.uniform1f(P.final.u.uCorner, corner ? 1 : 0); quad();
  }

  // Drawing costs power, so while idle it slows down, and in the corner it stops after a while.
  let last = 0, frozen = false, asleep = false, quiet = 0;
  function wake() { quiet = performance.now(); if (asleep) { asleep = false; last = quiet; requestAnimationFrame(frame); } }
  function frame(now) {
    if (frozen) return;
    const idle = s.mode === "idle";
    if (idle && now - quiet > 15000 && document.documentElement.classList.contains("corner")) { asleep = true; return; }
    requestAnimationFrame(frame);
    if (now - last < (idle ? 31 : 0)) return;
    step(Math.min(.05, (now - last) / 1000 || .016)); last = now; render();
  }
  window.orb = {
    wake,
    set(mode) { s.mode = mode; s.level = 0; wake(); },
    level(v) { s.level = Math.max(0, Math.min(1, v)); },
    lift(on) { s.liftTo = on ? .24 : .06; },               // makes room for text underneath
    freeze() { frozen = true; }, advance(seconds) { for (let i = 0; i < seconds * 60; i++) step(1 / 60); render(); },
  };
  requestAnimationFrame(frame);
})();

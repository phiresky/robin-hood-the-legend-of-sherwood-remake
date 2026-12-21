struct Camera {
    view: mat4x4f,
    inverse: mat4x4f,
    light: mat4x4f,
    eye: vec4f,
    actor_light: mat4x4f,
}
@group(0) @binding(0) var<uniform> camera: Camera;
@group(0) @binding(1) var<storage, read> poses: array<mat4x4f>;
struct Influence {
    joints: vec4u,
    weights: vec4f,
}
@group(1) @binding(2) var<storage, read> influences: array<Influence>;
@group(1) @binding(0) var atlas: texture_2d<f32>;
@group(1) @binding(1) var linear_sampler: sampler;
@group(2) @binding(0) var shadow: texture_depth_2d;
@group(2) @binding(1) var compare: sampler_comparison;
@group(2) @binding(2) var actor_shadow: texture_depth_2d;
struct Mesh {
    @location(0) p: vec3f,
    @location(1) n: vec3f,
    @location(2) tint: vec3f,
    @location(3) a: vec4f,
    @location(4) b: vec4f,
    @location(5) c: vec4f,
    @location(6) d: vec4f,
    @location(7) palette: f32,
    @builtin(vertex_index) index: u32,
}
struct Output {
    @builtin(position) clip: vec4f,
    @location(0) p: vec3f,
    @location(1) n: vec3f,
    @location(2) tint: vec3f,
    @location(3) @interpolate(flat) actor: u32,
}
fn transform(v: Mesh, vp: mat4x4f) -> Output {
    var model = mat4x4f(v.a,v.b,v.c,v.d);
    if v.palette > 0. {
        let skin = influences[v.index];
        let j = skin.joints + vec4u(u32(v.palette));
        let w = skin.weights;
        model = model * (poses[j.x]*w.x + poses[j.y]*w.y + poses[j.z]*w.z + poses[j.w]*w.w);
    }
    let p = model * vec4f(v.p,1.);
    // Untextured equipment stores sRGB vertex colors. Textured vertices
    // carry UV coordinates and a negative sentinel in the blue channel.
    let rgb = max(v.tint,vec3f(0.));
    let linear = select(pow((rgb+.055)/1.055,vec3f(2.4)),rgb/12.92,rgb<=vec3f(.04045));
    let tint = select(linear,v.tint,v.tint.z<0.);
    return Output(vp*p,p.xyz,(model*vec4f(v.n,0.)).xyz,tint,u32(v.palette>0.));
}
@vertex fn vertex(v: Mesh) -> Output { return transform(v,camera.view); }
@vertex fn caster(v: Mesh) -> Output {
    if v.palette > 0. { return transform(v,camera.actor_light); }
    return transform(v,camera.light);
}
fn albedo(tint: vec3f) -> vec4f {
    return select(vec4f(tint,1.), textureSample(atlas,linear_sampler,tint.xy), tint.z<0.);
}
@fragment fn cutout(v: Output) {
    if albedo(v.tint).a < 0.45 { discard; }
}
@fragment fn ring(v: Output) -> @location(0) vec4f {
    if v.tint.z > -1.5 {
        return textureSampleLevel(atlas,linear_sampler,v.tint.xy,0.);
    }
    // Four rotating arrowheads on a fine band. Evaluate the distance at
    // fragment resolution so the footprint stays smooth at close range.
    let p = (v.tint.xy - .5) * 2.;
    let a = v.n.x * (1.57079633 / 9.);
    let q = abs(vec2f(p.x*cos(a)-p.y*sin(a),p.x*sin(a)+p.y*cos(a)));
    let x = max(q.x,q.y);
    let y = min(q.x,q.y);
    let band = abs(length(p)-.756) - .032;
    let arrow = max(.624-x, x+1.6*y-.96);
    let d = min(band,arrow);
    let aa = max(fwidth(d)*.62,.001);
    let coverage = 1.-smoothstep(-aa,aa,d);
    let rim = 1.-smoothstep(.028-aa,.028+aa,d);
    let color = select(vec3f(.012,.98,.11),vec3f(1.,.026,.006),v.n.z>.5);
    return vec4f(color*mix(.09,1.,coverage),rim*.93);
}
const haze = vec3f(.75,.70,.54);
@fragment fn surface(v: Output) -> @location(0) vec4f {
    let color = albedo(v.tint);
    if color.a < 0.45 { discard; }
    let light = (camera.light * vec4f(v.p,1.)).xyz;
    let uv = light.xy * vec2f(.5,-.5)+.5;
    let lit = textureSampleCompareLevel(shadow,compare,uv,light.z-.00016);
    let visibility = mix(lit,1.,smoothstep(.82,.99,max(abs(light.x),abs(light.y))));
    let actor = (camera.actor_light * vec4f(v.p,1.)).xyz;
    let actor_lit = textureSampleCompareLevel(actor_shadow,compare,actor.xy*vec2f(.5,-.5)+.5,actor.z-.00016);
    let actor_visibility = mix(actor_lit,1.,smoothstep(.82,.99,max(abs(actor.x),abs(actor.y))));
    let sun = normalize(vec3f(-.48,.87,.18));
    let n = normalize(v.n);
    let diffuse = max(dot(n,sun),0.);
    // The editor's exterior already includes painted directional shading.
    // Keep that contrast and let the shadow map darken receiving surfaces.
    let painted = vec3f(1.0) * mix(1.,.52,(1.-visibility)*max(n.y,0.))
        * mix(1.,.24,(1.-actor_visibility)*max(n.y,0.));
    let ambient = vec3f(.43,.42,.38) + .09*n.y;
    let actor_light = ambient + vec3f(.97,.88,.72)*diffuse*min(visibility,actor_visibility);
    let c = color.rgb * select(painted,actor_light,v.actor!=0u);
    let fog = smoothstep(1450.,3100.,distance(v.p,camera.eye.xyz)) * .38 * camera.eye.w;
    return vec4f(mix(c,haze,fog),1.);
}
struct Sky {
    @builtin(position) clip: vec4f,
    @location(0) ray: vec3f,
}
@vertex fn horizon(@builtin(vertex_index) i: u32) -> Sky {
    let xy = array<vec2f,3>(vec2f(-1.,-1.),vec2f(3.,-1.),vec2f(-1.,3.))[i];
    let far = camera.inverse*vec4f(xy,1.,1.);
    return Sky(vec4f(xy,1.,1.),far.xyz/far.w-camera.eye.xyz);
}
@fragment fn air(v: Sky) -> @location(0) vec4f {
    let ray = normalize(v.ray);
    return vec4f(mix(haze,vec3f(.084,.285,.587),smoothstep(-.05,.6,ray.y)),1.);
}

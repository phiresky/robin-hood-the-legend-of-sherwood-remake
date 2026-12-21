struct Camera {
    view: mat4x4f,
    inverse: mat4x4f,
    light: mat4x4f,
    eye: vec4f,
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
    return Output(vp*p,p.xyz,(model*vec4f(v.n,0.)).xyz,v.tint);
}
@vertex fn vertex(v: Mesh) -> Output { return transform(v,camera.view); }
@vertex fn caster(v: Mesh) -> Output { return transform(v,camera.light); }
fn albedo(tint: vec3f) -> vec4f {
    return select(vec4f(tint,1.), textureSample(atlas,linear_sampler,tint.xy), tint.z<0.);
}
@fragment fn cutout(v: Output) {
    if albedo(v.tint).a < 0.45 { discard; }
}
const haze = vec3f(.88,.855,.765);
@fragment fn surface(v: Output) -> @location(0) vec4f {
    let color = albedo(v.tint);
    if color.a < 0.45 { discard; }
    let light = (camera.light * vec4f(v.p,1.)).xyz;
    let uv = light.xy * vec2f(.5,-.5)+.5;
    let lit = textureSampleCompareLevel(shadow,compare,uv,light.z-.00016);
    let visibility = mix(lit,1.,smoothstep(.82,.99,max(abs(light.x),abs(light.y))));
    let sun = normalize(vec3f(-.48,.87,.18));
    let n = normalize(v.n);
    let diffuse = max(dot(n,sun),0.);
    let ambient = vec3f(.48,.52,.58) + .08*n.y;
    let c = color.rgb * (ambient + vec3f(.54,.49,.40)*diffuse*visibility);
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
    return vec4f(mix(haze,vec3f(.32,.57,.79),smoothstep(-.05,.6,ray.y)),1.);
}

#version 430
layout(local_size_x=128) in;
layout(std430,binding=0) readonly buffer Positions {vec4 points[];};
layout(std430,binding=1) readonly buffer Matrices {vec4 axes[];};
layout(std430,binding=2) readonly buffer Reference {vec2 target[];};
layout(std430,binding=3) coherent buffer Grid {uint density[];};
layout(std430,binding=4) coherent buffer Derivatives {float derivative[];};
layout(std430,binding=5) buffer Result {vec4 result[];};
layout(std430,binding=6) buffer Energy {float energy[];};
uniform int size, count, views;
uniform float spatial;
const float scale=1048576.;
shared float sums[128];

void main(){
    int lane=int(gl_LocalInvocationID.x), layer=int(gl_WorkGroupID.x);
    int cam=2*(layer%views), base=layer*size*size, start=layer/views*count;
    vec3 a=axes[cam].xyz, b=axes[cam+1].xyz;
    for(int j=lane;j<size*size;j+=128) density[base+j]=0u;
    memoryBarrierBuffer(); barrier();
    for(int i=lane;i<count;i+=128){
        vec4 p=points[start+i];
        vec2 q=vec2(dot(a,p.xyz),dot(b,p.xyz)) + float(size/2)-.5;
        if(any(lessThan(q,vec2(0)))||any(greaterThanEqual(q,vec2(size-1))))continue;
        int j=base+int(q.x)+size*int(q.y);
        float s=fract(q.x), t=fract(q.y), w=p.w*scale;
        atomicAdd(density[j],uint(round(w*(1.-s)*(1.-t))));
        atomicAdd(density[j+1],uint(round(w*s*(1.-t))));
        atomicAdd(density[j+size],uint(round(w*(1.-s)*t)));
        atomicAdd(density[j+size+1],uint(round(w*s*t)));
    }
    memoryBarrierBuffer(); barrier();
    float value=0.;
    // Each invocation owns one 4x4 tile, including the pooled derivative.
    int tiles=size/4;
    for(int tile=lane;tile<tiles*tiles;tile+=128){
        int origin=base+4*(tile%tiles+size*(tile/tiles));
        float e[16], r[16], coarse=0.;
        for(int z=0;z<16;z++){
            int j=origin+z%4+size*(z/4);
            e[z]=exp(-float(density[j])/scale);
            // A negative target means the carrier hides this pixel.
            r[z]=target[j].x<0.?0.:1.-e[z]-target[j].x;
            coarse+=r[z]/16.;
        }
        value+=.5*spatial*16.*coarse*coarse;
        for(int z=0;z<16;z++){
            int j=origin+z%4+size*(z/4);
            float weight=1.+spatial*target[j].y;
            value+=.5*weight*r[z]*r[z];
            derivative[j]=target[j].x<0.?0.:e[z]*(weight*r[z]+spatial*coarse);
        }
    }
    sums[lane]=value;
    memoryBarrierBuffer(); barrier();
    for(int stride=64;stride>0;stride/=2){
        if(lane<stride)sums[lane]+=sums[lane+stride];
        barrier();
    }
    if(lane==0)energy[layer]=sums[0];
    for(int i=lane;i<count;i+=128){
        vec4 p=points[start+i];
        vec2 q=vec2(dot(a,p.xyz),dot(b,p.xyz)) + float(size/2)-.5;
        vec3 g=vec3(0);
        if(all(greaterThanEqual(q,vec2(0)))&&all(lessThan(q,vec2(size-1)))){
            int j=base+int(q.x)+size*int(q.y);
            float s=fract(q.x),t=fract(q.y);
            float dx=mix(derivative[j+1]-derivative[j],derivative[j+size+1]-derivative[j+size],t);
            float dy=mix(derivative[j+size]-derivative[j],derivative[j+size+1]-derivative[j+1],s);
            g=p.w*(a*dx+b*dy);
        }
        result[layer*count+i]=vec4(g,0);
    }
}

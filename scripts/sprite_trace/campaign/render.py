"""Offscreen EGL renderer for the campaign GLBs and their ground shadows."""

import moderngl as gl
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation as Rot
from skin import Actor

ctx = gl.create_standalone_context(backend="egl")
ctx.enable(gl.DEPTH_TEST)
pg = ctx.program(
    vertex_shader="""#version 330
in vec3 pos;in vec3 n;in vec2 uv;in vec3 rgb;out vec3 normal;out vec2 st;out vec3 color;uniform mat3 turn;uniform mat3 tilt;uniform vec3 center;uniform float zoom;uniform int mask;
void main(){
 vec3 p=turn*pos;normal=turn*n;st=uv;color=rgb;
 if(mask==1)p=vec3(p.x,0,p.z+.065*p.y);
 p=tilt*(p-center);gl_Position=vec4(p.xy*zoom,-p.z*.22,1);
}""",
    fragment_shader="""#version 330
in vec3 normal;in vec2 st;in vec3 color;out vec4 outColor;uniform sampler2D diffuse;uniform int mask;
void main(){
 if(mask==1){outColor=vec4(0,0,1,1);return;}
 vec3 N=normalize(normal),L=normalize(vec3(-.72,.92,.72));
 vec3 base=st.x<0.?color:texture(diffuse,st).rgb;
 float rim=pow(max(0.,1.-abs(N.z)),2.)*max(0.,dot(N,normalize(vec3(1,.4,-.6))));
 outColor=vec4(base*(vec3(.62,.60,.59)+.14*N.y+max(0.,dot(N,L))*vec3(.74,.67,.55))+.22*rim,1);
}""",
)


def buf(q):
    return ctx.buffer(q.astype("f").tobytes())


def rot(axis, ang):
    return Rot.from_euler(axis, ang, degrees=True).as_matrix()


def mat(key, q):
    pg[key].write(q.T.astype("f").tobytes())


class Model:
    def __init__(self, name, size=720, *, actions=None, models="models"):
        self.name = name
        path = str(models) + "/" + name + ".glb"
        if actions is None:
            m = Actor(path)
        else:
            # A short shot needs only a handful of the bank's animation channels.
            from pathlib import Path

            from carryfit import subset

            m, _ = subset(Path(path), tuple(actions))
        self.m = m
        self.size = size
        self.fb = ctx.simple_framebuffer((size, size), components=4)
        atlas, coordinates = m.render_atlas()
        self.tex = ctx.texture(atlas.size, 3, atlas.tobytes())
        self.tex.build_mipmaps()
        self.tex.use()
        self.clips = {b.name: b for b in m.a.animations}
        self.parts = []
        for j, node in enumerate(m.nodes):
            if node.mesh is None:
                continue
            for pr in m.a.meshes[node.mesh].primitives:
                at = pr.attributes
                v = m.get(at.POSITION)
                n = m.get(at.NORMAL)
                if at.TEXCOORD_0 != None:
                    uv = coordinates(pr)
                    rgb = np.zeros_like(v)
                else:
                    uv = -np.ones((len(v), 2))
                    rgb = m.get(at.COLOR_0) ** (1 / 2.2)
                vb, nb = buf(v), buf(n)
                vao = ctx.vertex_array(
                    pg,
                    [
                        (vb, "3f", "pos"),
                        (nb, "3f", "n"),
                        (buf(uv), "2f", "uv"),
                        (buf(rgb), "3f", "rgb"),
                    ],
                    ctx.buffer(m.get(pr.indices).astype("i4").tobytes()),
                )
                self.parts.append((j, at, v, n, vb, nb, vao))
        self.H = np.ptp(m.skin(m.transforms())[:, 1])

    def pose(self, action, k):
        m = self.m
        clip = self.clips[action]
        over = {}
        for c in clip.channels:
            sm = clip.samplers[c.sampler]
            over[m.nodes[c.target.node].name, c.target.path] = m.get(sm.output)[k]
        M = m.transforms(over)
        for j, nd in enumerate(m.nodes):
            if (nd.name, "scale") in over:
                M[j, :3, :3] = (
                    Rot.from_quat(over[nd.name, "rotation"]).as_matrix()
                    * over[nd.name, "scale"]
                )
        for j, at, v, n, vb, nb, vao in self.parts:
            if at.JOINTS_0 is None:
                V = v @ M[j, :3, :3].T + M[j, :3, 3]
                N = n @ M[j, :3, :3].T
            else:
                W = (M[m.ids] @ m.inv).astype("f")
                T = np.einsum(
                    "vijk,vi->vjk", W[m.get(at.JOINTS_0)], m.get(at.WEIGHTS_0)
                )
                V = np.einsum("vij,vj->vi", T[:, :3, :3], v) + T[:, :3, 3]
                N = np.einsum("vij,vj->vi", T[:, :3, :3], n)
            vb.write(V.astype("f").tobytes())
            nb.write(N.astype("f").tobytes())

    def show(self, angle, pitch=10, zoom=None, y=0.5, mask=0):
        self.fb.use()
        self.fb.clear()
        self.tex.use()
        mat("turn", rot("y", angle))
        mat("tilt", rot("x", pitch))
        pg["mask"].value = mask
        pg["zoom"].value = zoom or 1.64 / self.H
        pg["center"].value = (0, y * self.H, 0)
        for *_, vao in self.parts:
            vao.render()
        return Image.frombytes(
            "RGBA", (self.size, self.size), self.fb.read(components=4)
        ).transpose(Image.Transpose.FLIP_TOP_BOTTOM)


names = [
    "Friar Tuck",
    "LittleJohn",
    "LadyMarian",
    "Stuteley",
    "WillScarlet",
    "RobinHood",
]

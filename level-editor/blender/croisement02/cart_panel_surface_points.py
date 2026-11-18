"""Return visible source-camera samples on selected frozen cart surfaces."""
import numpy as np
from cart_motion_glb_survey import SIN,COS
BASIS=np.array([[1.,0,0],[0,-COS,SIN],[0,SIN,COS]])

def visible_points(meshes,parts,box,step=2):
    x0,y0,x1,y1=box
    yy,xx=np.mgrid[y0:y1:step,x0:x1:step]
    screen=np.c_[xx.ravel(),yy.ravel()]
    depth=np.full(len(screen),-np.inf)
    xyz=np.zeros((len(screen),3))
    names=np.full(len(screen),'',object)
    for name,vertices,faces in meshes:
        projected=vertices@BASIS.T
        for face in faces:
            triangle=projected[face]
            a=triangle[0,:2];b=triangle[1,:2]-a;c=triangle[2,:2]-a
            determinant=b[0]*c[1]-b[1]*c[0]
            if abs(determinant)<1e-9:continue
            q=screen-a
            u=(q[:,0]*c[1]-q[:,1]*c[0])/determinant
            w=(b[0]*q[:,1]-b[1]*q[:,0])/determinant
            z=(1-u-w)*triangle[0,2]+u*triangle[1,2]+w*triangle[2,2]
            keep=(u>=0)&(w>=0)&(u+w<=1)&(z>depth)
            xyz[keep]=(1-u[keep,None]-w[keep,None])*vertices[face[0]]+u[keep,None]*vertices[face[1]]+w[keep,None]*vertices[face[2]]
            depth[keep]=z[keep];names[keep]=name
    keep=np.isin(names,list(parts))
    return xyz[keep],screen[keep],names[keep]

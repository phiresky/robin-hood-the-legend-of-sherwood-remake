import contextlib
import io
import unittest
from collections import Counter
import numpy as np
from cart_adaptive_source_warp import refine


class AdaptiveSourceWarpTest(unittest.TestCase):
    def test_thin_strip_stays_conforming_and_preserves_uvs(self):
        vertices=np.array([[0,0,0,0,0],[4.4,0,0,1,0],[4.4,.08,0,1,1],[0,.08,0,0,1]],float)
        def warp(points):
            result=points.copy();result[:,2]+=.3*np.sin(points[:,0]*2);return result
        with contextlib.redirect_stdout(io.StringIO()):
            triangles,parents,history=refine(vertices[[[0,1,2],[0,2,3]]],warp,tolerance=.01)
        self.assertEqual(history[-1]['bad_faces'],0)
        np.testing.assert_allclose(triangles[:,:,0]/4.4,triangles[:,:,3])
        np.testing.assert_allclose(triangles[:,:,1]/.08,triangles[:,:,4])
        self.assertEqual(len(parents),len(triangles))
        edges=Counter()
        for triangle in triangles:
            for i in range(3):edges[tuple(sorted((tuple(triangle[i,:3]),tuple(triangle[(i+1)%3,:3]))))]+=1
        for (a,b),count in edges.items():
            self.assertIn(count,[1,2])
            if count==1:self.assertTrue(any(abs(a[axis]-value)<1e-12 and abs(b[axis]-value)<1e-12 for axis,value in [(0,0),(0,4.4),(1,0),(1,.08)]),'Interior crack or T-junction')
        samples=np.array([[.2,.3,.5],[.1,.8,.1],[.6,.1,.3],[.05,.45,.5]])
        source=np.einsum('ki,nij->nkj',samples,triangles[:,:,:3]);actual=warp(source.reshape(-1,3)).reshape(source.shape);vertex_warp=warp(triangles[:,:,:3].reshape(-1,3)).reshape(-1,3,3);linear=np.einsum('ki,nij->nkj',samples,vertex_warp)
        self.assertLess(float(np.linalg.norm(actual-linear,axis=2).max()),.012)


if __name__=='__main__':unittest.main()

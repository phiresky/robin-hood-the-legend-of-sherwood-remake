"""Conforming refinement of an existing triangle mesh under a nonlinear warp."""
import numpy as np


def point_key(point):
    return tuple(point[:3])


def edge_key(a, b):
    return tuple(sorted((point_key(a), point_key(b))))


def refine(triangles, warp, tolerance=.005, max_rounds=16):
    parents=np.arange(len(triangles),dtype=np.int32)
    history=[]
    for iteration in range(max_rounds):
        positions=triangles[:,:,:3]
        moved=warp(positions.reshape(-1,3)).reshape(positions.shape)
        midpoints=(positions+np.roll(positions,-1,axis=1))*.5
        moved_mid=warp(midpoints.reshape(-1,3)).reshape(positions.shape)
        linear_mid=(moved+np.roll(moved,-1,axis=1))*.5
        errors=np.linalg.norm(moved_mid-linear_mid,axis=2)
        center_error=np.linalg.norm(warp(positions.mean(1))-moved.mean(1),axis=1)
        bad=(errors.max(1)>tolerance)|(center_error>tolerance)
        history.append(dict(iteration=iteration,triangles=len(triangles),bad_faces=int(bad.sum()),maximum_edge_error=float(errors.max()),maximum_center_error=float(center_error.max())))
        print(history[-1],flush=True)
        if not bad.any():return triangles,parents,history
        requested=set()
        for index in np.flatnonzero(bad):
            # Longest-edge bisection prevents a thin atlas triangle from
            # repeatedly splitting its short edge while retaining a long chord.
            edge=int(np.linalg.norm(positions[index]-np.roll(positions[index],-1,axis=0),axis=1).argmax())
            requested.add(edge_key(triangles[index,edge],triangles[index,(edge+1)%3]))
        output=[];output_parents=[]
        for triangle,parent in zip(triangles,parents):
            local=[triangle]
            for edge in range(3):
                key=edge_key(triangle[edge],triangle[(edge+1)%3])
                if key not in requested:continue
                split=[]
                for item in local:
                    found=False
                    for j in range(3):
                        if edge_key(item[j],item[(j+1)%3])!=key:continue
                        a,b,c=item[j],item[(j+1)%3],item[(j+2)%3];mid=(a+b)*.5
                        split.extend([np.array([a,mid,c]),np.array([mid,b,c])]);found=True;break
                    if not found:split.append(item)
                local=split
            output.extend(local);output_parents.extend([parent]*len(local))
        triangles=np.asarray(output);parents=np.asarray(output_parents,dtype=np.int32)
        assert len(triangles)<500000,'Unexpected refinement growth; inspect the warp instead of continuing.'
    raise RuntimeError('Warp refinement did not reach its approximation tolerance')

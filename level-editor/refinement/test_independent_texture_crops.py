"""Independent texture channels crop without changing source geometry or UVs."""
from pathlib import Path
import copy
import sys
import unittest
import numpy as np
sys.path.insert(0, str(Path(__file__).parent / 'blender'))
from independent_texture_crops import plan_crops, apply_crops, uv_transform


def fixture():
    uv0=np.array([[.2,.3],[.3,.3],[.2,.4]],dtype='<f4')
    uv1=np.array([[.6,.6],[.7,.6],[.6,.7]],dtype='<f4')
    binary=uv0.tobytes()+uv1.tobytes()
    doc=dict(asset=dict(version='2.0'),buffers=[dict(byteLength=len(binary))],
        bufferViews=[dict(buffer=0,byteOffset=0,byteLength=24),dict(buffer=0,byteOffset=24,byteLength=24)],
        accessors=[dict(bufferView=i,componentType=5126,count=3,type='VEC2')for i in range(2)],
        materials=[dict(pbrMetallicRoughness=dict(baseColorFactor=[.5,.6,.7,.8],baseColorTexture=dict(index=0,texCoord=0)),
                        emissiveTexture=dict(index=1,texCoord=1),emissiveFactor=[.2,.3,.4])],
        textures=[dict(source=0),dict(source=1)],images=[{},{}],
        meshes=[dict(primitives=[dict(attributes=dict(TEXCOORD_0=0,TEXCOORD_1=1),material=0)])],
        nodes=[dict(mesh=0)],scenes=[dict(nodes=[0])],scene=0)
    return doc,[binary]


class IndependentCropsTest(unittest.TestCase):
    def test_tiny_physical_crop_retained_without_blocking_emission(self):
        doc,buffers=fixture()
        doc['materials'][0]['alphaMode']='MASK'
        uv=np.array([[0, .008], [1, .008], [0, .992]], dtype='<f4')
        buffers=[uv.tobytes()+buffers[0][24:]]
        plan=plan_crops(doc,buffers,{0:[1000,1000],1:[1000,1000]},padding=1,multiple=1)
        self.assertNotIn(0,plan['crops'])
        self.assertIn('less than 2%',plan['refused'][0][0])
        self.assertIn(1,plan['crops'])
        result=apply_crops(doc,plan['crops'])
        self.assertEqual(result['materials'][0]['pbrMetallicRoughness'],doc['materials'][0]['pbrMetallicRoughness'])
        doc['materials'][0]['alphaMode']='OPAQUE'
        self.assertIn(0,plan_crops(doc,buffers,{0:[1000,1000],1:[1000,1000]},padding=1,multiple=1)['crops'])

    def test_independent_channels_keep_texel_addresses_and_factors(self):
        doc,buffers=fixture();frozen=copy.deepcopy(doc);plan=plan_crops(doc,buffers,{0:[100,100],1:[100,100]},padding=2,multiple=1)
        self.assertEqual(set(plan['crops']),{0,1});self.assertNotEqual(plan['crops'][0]['box'],plan['crops'][1]['box'])
        result=apply_crops(doc,plan['crops']);self.assertEqual(doc,frozen)
        for field in ('accessors','bufferViews','meshes','nodes','scenes','buffers'):self.assertEqual(result[field],doc[field])
        for channel,image in [('baseColorTexture',0),('emissiveTexture',1)]:
            before=doc['materials'][0]['pbrMetallicRoughness'][channel]if image==0 else doc['materials'][0][channel]
            after=result['materials'][0]['pbrMetallicRoughness'][channel]if image==0 else result['materials'][0][channel]
            coord,scale,offset=uv_transform(after);self.assertEqual(coord,image)
            uv=np.array([.23,.34]if image==0 else[.64,.65]);crop=plan['crops'][image]
            np.testing.assert_allclose((uv*scale+offset)*crop['size']+np.array(crop['box'][:2]),uv*100,atol=1e-12)
        self.assertEqual(result['materials'][0]['emissiveFactor'],[.2,.3,.4])
        self.assertEqual(result['materials'][0]['pbrMetallicRoughness']['baseColorFactor'],[.5,.6,.7,.8])
        self.assertIn('KHR_texture_transform',result['extensionsRequired'])

    def test_shared_image_unions_every_channel_and_mesh(self):
        doc,buffers=fixture();doc['textures'][1]['source']=0
        extra=copy.deepcopy(doc['meshes'][0]);extra['primitives'][0]['attributes']['TEXCOORD_0']=1;doc['meshes'].append(extra)
        plan=plan_crops(doc,buffers,{0:[100,100]},padding=2,multiple=1);box=plan['crops'][0]['box']
        self.assertLessEqual(box[0],18);self.assertGreaterEqual(box[2],72);self.assertLessEqual(box[1],28);self.assertGreaterEqual(box[3],72)

    def test_existing_transform_and_texcoord_override_are_composed(self):
        doc,buffers=fixture();info=doc['materials'][0]['pbrMetallicRoughness']['baseColorTexture'];info['extensions']={'KHR_texture_transform':dict(texCoord=1,scale=[.5,.5],offset=[.1,.1],rotation=0)}
        plan=plan_crops(doc,buffers,{0:[100,100],1:[100,100]},padding=2,multiple=1);result=apply_crops(doc,plan['crops']);after=result['materials'][0]['pbrMetallicRoughness']['baseColorTexture'];coord,scale,offset=uv_transform(after);self.assertEqual(coord,1);self.assertEqual(after['texCoord'],0)
        uv=np.array([.63,.67]);crop=plan['crops'][0];np.testing.assert_allclose((uv*scale+offset)*crop['size']+crop['box'][:2],(uv*.5+.1)*100)

    def test_tiled_axis_is_kept_and_other_axis_can_crop(self):
        doc,buffers=fixture();values=np.frombuffer(buffers[0],dtype='<f4').copy();values[0]=-2;values[2]=3;buffers=[values.tobytes()]
        plan=plan_crops(doc,buffers,{0:[100,100],1:[100,100]},padding=2,multiple=1);self.assertEqual(plan['crops'][0]['box'][::2],[0,100]);self.assertEqual(plan['crops'][0]['retained_wrap_axes'],[0])

    def test_unsupported_use_prevents_shared_image_crop(self):
        for mode in ['rotation','unused','animated','fifth_uv','alternative']:
            doc,buffers=fixture();info=doc['materials'][0]['pbrMetallicRoughness']['baseColorTexture']
            if mode=='rotation':info['extensions']={'KHR_texture_transform':{'rotation':.2}}
            if mode=='unused':doc['materials'].append(copy.deepcopy(doc['materials'][0]))
            if mode=='animated':doc['animations']=[dict(channels=[dict(target=dict(extensions={'KHR_animation_pointer':{'pointer':'/materials/0/pbrMetallicRoughness/baseColorTexture/extensions/KHR_texture_transform/offset'}}))])]
            if mode=='fifth_uv':info['texCoord']=4
            if mode=='alternative':doc['textures'][0]['extensions']={'EXT_texture_webp':{'source':1}}
            plan=plan_crops(doc,buffers,{0:[100,100],1:[100,100]});self.assertNotIn(0,plan['crops'],mode);self.assertIn(0,plan['refused'],mode)

    def test_inactive_mesh_crop_not_counted_as_runtime_saving(self):
        doc,buffers=fixture();doc['scenes'][0]['nodes']=[]
        plan=plan_crops(doc,buffers,{0:[100,100],1:[100,100]});self.assertGreater(plan['saved_pixels_all_declared'],0);self.assertEqual(plan['saved_pixels_active'],0)


if __name__=='__main__':unittest.main()

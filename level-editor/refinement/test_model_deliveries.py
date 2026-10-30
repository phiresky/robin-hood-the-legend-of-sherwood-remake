import hashlib
import json
from pathlib import Path
import tempfile
import struct
import copy
import unittest
from model_deliveries import parse_registry, merge_registry, write_registry, validate_material_indices


class ModelDeliveriesTest(unittest.TestCase):
    def test_receipts_bind_state_models_and_merges_preserve_other_deliveries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def fixture(name):
                source=f'mission-states/{name}.glb'; target=f'mission-states/{name}.lossy.glb'
                (root/source).parent.mkdir(exist_ok=True)
                (root/source).write_bytes(b'source'+name.encode()); (root/target).write_bytes(b'delivery'+name.encode())
                entry=dict(model=source,lossy_model=target,model_sha256=hashlib.sha256((root/source).read_bytes()).hexdigest(),lossy_sha256=hashlib.sha256((root/target).read_bytes()).hexdigest())
                (root/(target+'.receipt.json')).write_text(json.dumps(dict(source=entry['model_sha256'],output=entry['lossy_sha256'])))
                return entry
            first,second=fixture('cart'),fixture('net')
            write_registry(root,[first]);write_registry(root,[second])
            self.assertEqual(len(merge_registry(root,[])['models']),2)
            previous=(root/'model-deliveries.json').read_bytes()
            (root/second['model']).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'source changed'):write_registry(root,[])
            self.assertEqual(previous,(root/'model-deliveries.json').read_bytes())
            staged=root/'staged';staged.write_bytes(b'sourcenet')
            self.assertEqual(len(merge_registry(root,[],files={second['model']:staged})['models']),2)
            (root/first['lossy_model']).write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'output changed'):merge_registry(root,[],files={second['model']:staged})

    def test_unsafe_duplicate_and_unbound_entries_rejected(self):
        entry=dict(model='mission-states/a.glb',lossy_model='mission-states/a.lossy.glb',model_sha256='a'*64,lossy_sha256='b'*64)
        for invalid in [{**entry,'model':'../a.glb'},{**entry,'lossy_model':entry['model']},{**entry,'model_sha256':'abc'}]:
            with self.assertRaises(ValueError):parse_registry(dict(version=1,models=[invalid]))
        with self.assertRaises(ValueError):parse_registry(dict(version=1,models=[entry,entry]))

class MaterialIndicesTest(unittest.TestCase):
    def test_crop_transform_allowed_but_material_reorder_and_mesh_edits_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a.glb',Path(tmp)/'b.glb'
            def write(path,doc):
                raw=json.dumps(doc).encode();raw+=b' '*((-len(raw))%4)
                path.write_bytes(struct.pack('<4sIIII',b'glTF',2,20+len(raw),len(raw),0x4e4f534a)+raw)
            doc={'materials':[{'name':'first','pbrMetallicRoughness':{'baseColorTexture':{'index':0}}},{'name':'second'}],
                 'meshes':[{'primitives':[{'material':0,'attributes':{'POSITION':0}}]}]}
            write(a,doc);after=copy.deepcopy(doc)
            after['materials'][0]['pbrMetallicRoughness']['baseColorTexture']['extensions']={'KHR_texture_transform':{'scale':[2,2]}}
            write(b,after);validate_material_indices(a,b)
            after['materials'].reverse();write(b,after)
            with self.assertRaisesRegex(ValueError,'material semantics/order'):validate_material_indices(a,b)
            after=copy.deepcopy(doc);after['meshes'][0]['primitives'][0]['material']=1;write(b,after)
            with self.assertRaisesRegex(ValueError,'meshes'):validate_material_indices(a,b)

if __name__=='__main__':unittest.main()

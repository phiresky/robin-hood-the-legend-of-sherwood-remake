from pathlib import Path
import json,hashlib,struct
P=Path(__file__).resolve().parent
out=P/'export-v4';path=out/'model.glb';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert not (out/'report.json').exists()
source=P.parent/'tree16-root-input-oct19-v1/level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2/model.blend'
assert sha(source)=='d871227729c59c978bcf121c1a07852c46ddfc52875bff3aaeb92af752d12bab'
shader_values=json.loads((P/'export-shader-values-v4.json').read_text())
assert shader_values['Base Color']==[0,0,0,1] and shader_values['Emission Strength']==1 and shader_values['Specular IOR Level']==.5
report={'status':'PRIVATE_SCENERY_EXPORT_APPEARANCE_CONTACT_REVIEW_OPEN','source_sha256':sha(source),'canonical_changes':False,'pre_mapping_glb_sha256':sha(path),'remaining':'Inferred foot rim and final native composite/runtime review'}
raw=(out/'model.glb').read_bytes();jlen,jtype=struct.unpack_from('<II',raw,12);assert jtype==0x4e4f534a
doc=json.loads(raw[20:20+jlen]);tail=raw[20+jlen:];changed=[]
for i,m in enumerate(doc['materials']):
 if m.get('extras',{}).get('foliage_physical_opacity') is not True:continue
 assert 'KHR_materials_unlit' not in m.get('extensions',{})
 pbr=m['pbrMetallicRoughness'];assert doc['textures'][m['emissiveTexture']['index']]==doc['textures'][pbr['baseColorTexture']['index']]
 assert m['emissiveTexture'].get('texCoord',0)==pbr['baseColorTexture'].get('texCoord',0)
 assert m['emissiveFactor']==[1,1,1] and m['alphaMode']=='MASK' and m['alphaCutoff']==.5
 assert pbr.get('metallicFactor',1)==0 and pbr.get('roughnessFactor',1)==1
 previous=pbr.get('baseColorFactor',[1,1,1,1]);assert previous==[1,1,1,1]
 pbr['baseColorFactor']=[0,0,0,1];changed.append({'material':i,'before_base_color_factor':previous,'after_base_color_factor':pbr['baseColorFactor']})
assert len(changed)==1
encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4)
updated=struct.pack('<III',0x46546c67,2,20+len(encoded)+len(tail))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+tail
(out/'model.glb').write_bytes(updated)
assert updated[20+len(encoded):]==tail
report['temporary_emission_export_mapping']={'source_shader_values':shader_values,'physical_alpha_image_preserved':True,'source_model_unchanged':True,'black_diffuse_factor_restored':changed,'binary_geometry_and_image_chunk_unchanged_by_mapping':True,'specular_behavior_retained':True}

report['model_sha256']=sha(path)
(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

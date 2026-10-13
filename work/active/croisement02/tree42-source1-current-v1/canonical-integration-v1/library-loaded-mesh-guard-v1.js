 const loadedGroupProof=(id)=>{
  const document=v.bindings.document(),group=document.groups.find(g=>g.id===id),parts=document.objects.filter(p=>p.group===id),view=v.groupViews.get(id),expected=cfg.descriptor_sha256+cfg.static_model_sha256;
  if(!group||parts.length!==2||!view||v.externalAssetHashes.get('croisement02-tree-42')!==expected)return null;
  const visibleToScene=(object)=>{for(let p=object;p;p=p.parent){if(!p.visible)return false;if(p===v.scene)return true}return false};
  if(!visibleToScene(view.wrapper))return null;
  const rows=[];
  for(const part of parts){const p=v.partViews.get(part.id);if(!v.sourceNodes.has(part.node)||!p||p.wrapper.parent!==view.rot||!visibleToScene(p.wrapper)||!p.meshes.length)return null;
   for(const mesh of p.meshes){const materials=Array.isArray(mesh.material)?mesh.material:[mesh.material];if(!visibleToScene(mesh)||!mesh.geometry?.attributes?.position?.count||!materials.length)return null;
    for(const material of materials){const image=material.map?.image;if(!material.visible||!image||!(image.width>0&&image.height>0))return null;}
   }
   rows.push({id:part.id,node:part.node,meshes:p.meshes.length,vertices:p.meshes.reduce((n,m)=>n+m.geometry.attributes.position.count,0),textures:p.meshes.flatMap(m=>(Array.isArray(m.material)?m.material:[m.material]).map(t=>({width:t.map.image.width,height:t.map.image.height})))})
  }
  return {group:id,source_hash:expected,parts:rows};
 };

"""Bind actual saved foliage material state before precision-only export normalization."""
import hashlib
import bpy


def value(v):
    if isinstance(v,(str,int,float,bool)) or v is None:return v
    return [value(x) for x in v]


def material_state():
    result={}
    for material in bpy.data.materials:
        if not material.users:continue
        row={k:value(getattr(material,k)) for k in (
            'use_nodes','diffuse_color','use_backface_culling','surface_render_method',
            'blend_method','alpha_threshold','roughness','metallic') if hasattr(material,k)}
        nodes={};links=[]
        if material.node_tree:
            for node in material.node_tree.nodes:
                record={'type':node.bl_idname,'inputs':[
                    [i,socket.identifier,value(socket.default_value)]
                    for i,socket in enumerate(node.inputs) if hasattr(socket,'default_value')]}
                for name in ('interpolation','extension','projection','blend_type','operation','distribution'):
                    if hasattr(node,name):record[name]=value(getattr(node,name))
                if hasattr(node,'image') and node.image:
                    image=node.image
                    assert image.packed_file is not None, image.name
                    record['image']={'name':image.name,'size':list(image.size),
                        'colorspace':image.colorspace_settings.name,'alpha_mode':image.alpha_mode,
                        'packed_sha256':hashlib.sha256(bytes(image.packed_file.data)).hexdigest()}
                nodes[node.name]=record
            links=sorted([link.from_node.name,link.from_socket.identifier,
                          link.to_node.name,link.to_socket.identifier] for link in material.node_tree.links)
        row.update(nodes=nodes,links=links);result[material.name]=row
    return result

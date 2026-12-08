"""Blender background entry point for a photo scene or material-only update."""

import json
import math
import shutil
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


job, out, textures, mode, precision, *revision = sys.argv[sys.argv.index('--')+1:]
job, out, textures = map(Path,(job,out,textures))
out.mkdir(parents=True,exist_ok=True)
scene_plan = json.loads((Path(revision[0]) if revision else job/'scene.json').read_text(encoding='utf-8'))
GROUP_NAMES = {'floor':'地板','wall':'墙体','column':'柱和隔断','window':'窗组','opening':'门与开口',
               'ceiling':'天花和梁','light':'灯具','fixed':'固定装置','furniture':'家具'}
STYLE = {
    'white': ((.71,.70,.65),.65,None), 'floor':((.43,.43,.39),.48,'Floor'),
    'oak':((.49,.34,.22),.55,'Oak'), 'dark_wood':((.14,.085,.053),.55,'Wood'),
    'glass':((.84,.94,.98),.12,None), 'metal':((.35,.39,.42),.35,None),
    'fabric':((.47,.40,.29),.55,'Upholstery'), 'black':((.032,.037,.043),.48,None),
    'light':((.99,.9,.73),.38,None),
    'screen':((.034,.11,.19),.24,None), 'copper':((.43,.19,.066),.31,None),
}


def status(stage, **fields):
    print('ROOM_EVENT '+json.dumps({'event':stage,**fields},ensure_ascii=False),flush=True)


def surface(name, style, detail=None):
    color, roughness, prefix = style
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color,1)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = mat.diffuse_color
    shader.inputs['Roughness'].default_value = roughness
    if name == 'light':
        shader.inputs['Emission Color'].default_value = (*color,1)
        shader.inputs['Emission Strength'].default_value = 1.7
    if name == 'screen':
        shader.inputs['Emission Color'].default_value = (*color,1)
        shader.inputs['Emission Strength'].default_value = .45
    if name == 'glass':
        shader.inputs['Transmission Weight'].default_value = .96
        shader.inputs['IOR'].default_value = 1.46
    if name in ('metal','copper'):
        shader.inputs['Metallic'].default_value = .60
    if not (detail and prefix):
        return mat
    texture_dir = out/'textures'
    texture_dir.mkdir(exist_ok=True)
    for k,suffix in enumerate(('BaseColor','Normal','Roughness')):
        source = textures/f'{prefix}_{suffix}.png'
        dest = texture_dir/source.name
        if not dest.exists():
            shutil.copyfile(source,dest)
        image = bpy.data.images.load(str(dest),check_existing=True)
        if suffix!='BaseColor':
            image.colorspace_settings.name = 'Non-Color'
        node = tree.nodes.new('ShaderNodeTexImage')
        node.image = image
        node.location = (-560,280-k*270)
        if suffix=='Normal':
            normal = tree.nodes.new('ShaderNodeNormalMap')
            normal.location = (-290,20)
            normal.inputs['Strength'].default_value = .32
            tree.links.new(node.outputs['Color'],normal.inputs['Color'])
            tree.links.new(normal.outputs[0],shader.inputs['Normal'])
        else:
            tree.links.new(node.outputs['Color'],shader.inputs['Base Color' if suffix=='BaseColor' else suffix])
    return mat


def finish_object(object_, item, name, material, collection, matrix):
    object_.name = name
    object_.data.materials.append(material)
    for origin in tuple(object_.users_collection):
        origin.objects.unlink(object_)
    collection.objects.link(object_)
    object_.matrix_world = matrix @ object_.matrix_world
    object_['component_id'] = item['id']
    object_['category'] = item['category']
    return object_


def load_armchair():
    path = textures.parent/'furniture'/'wood_armchair.blend'
    if not path.is_file():
        return []
    with bpy.data.libraries.load(str(path), link=False) as (original, copied):
        copied.objects = original.objects
    staging = bpy.data.collections.new('读取木框椅')
    bpy.context.scene.collection.children.link(staging)
    for part in copied.objects:
        staging.objects.link(part)
    bpy.context.view_layer.update()
    pieces = [(part.name, part.data, part.matrix_world.copy(), tuple(Vector(v) for v in part.bound_box))
              for part in copied.objects if part.type == 'MESH']
    for part in copied.objects:
        bpy.data.objects.remove(part, do_unlink=True)
    bpy.data.collections.remove(staging)
    return pieces


def add_armchair(item, collection, matrix, label_, pieces):
    corners = [transform @ vertex for _, _, transform, bounds in pieces for vertex in bounds]
    low = Vector(tuple(min(v[axis] for v in corners) for axis in range(3)))
    high = Vector(tuple(max(v[axis] for v in corners) for axis in range(3)))
    scaled = Matrix.Diagonal((*[item['size'][axis] / (high[axis]-low[axis]) for axis in range(3)], 1))
    fit = matrix @ scaled @ Matrix.Translation(-(low+high)/2)
    for name, mesh, transform, _ in pieces:
        part = bpy.data.objects.new(label_+' / '+name.split(' | ')[0], mesh.copy())
        collection.objects.link(part)
        part.matrix_world = fit @ transform
        part['component_id'] = item['id']
        part['category'] = item['category']


def add_geometry(item, collection, materials, armchair):
    width,depth,height = item['size']
    matrix = Matrix.Translation(item['center']) @ Matrix.Rotation(math.radians(item['yaw']),4,'Z')
    material = materials[item['material']]
    label_ = item['label']+' ['+item['id']+']'

    def box(suffix, pos, size, shade=None, bevel=0, yaw=0, pitch=0, segments=3):
        if min(size)<.003:
            return
        a,b,c = [v/2 for v in size]
        vertices = [(-a,-b,-c),(a,-b,-c),(a,b,-c),(-a,b,-c),(-a,-b,c),(a,-b,c),(a,b,c),(-a,b,c)]
        faces = [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
        mesh = bpy.data.meshes.new(label_+suffix)
        mesh.from_pydata(vertices,[],faces)
        mesh.update()
        uv = mesh.uv_layers.new(name='UVMap')
        for poly in mesh.polygons:
            for index in poly.loop_indices:
                x,y,z = mesh.vertices[mesh.loops[index].vertex_index].co
                if abs(poly.normal.z)>.5: u,v = x,y
                elif abs(poly.normal.x)>.5: u,v = y,z
                else: u,v = x,z
                uv.data[index].uv = (u/.8,v/.8)
        object_ = bpy.data.objects.new(label_+suffix,mesh)
        bpy.context.collection.objects.link(object_)
        object_.location = pos
        object_.rotation_euler = (pitch, 0, yaw)
        bpy.context.view_layer.update()
        finish_object(object_,item,label_+suffix,shade or material,collection,matrix)
        if bevel:
            mod = object_.modifiers.new('圆角','BEVEL')
            mod.width = min(bevel,min(size)*.24)
            mod.segments = 2 if precision=='light' else segments
        return object_

    def cylinder(suffix, pos, size, shade, yaw=0, pitch=0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=.5, depth=1, location=pos, rotation=(pitch,0,yaw))
        cylinder_object = bpy.context.object
        for vertex in cylinder_object.data.vertices:
            for axis in range(3):
                vertex.co[axis] *= size[axis]
        for poly in cylinder_object.data.polygons:
            poly.use_smooth = len(poly.vertices) == 4
        finish_object(cylinder_object, item, label_+suffix, shade, collection, matrix)

    def star_feet(z, foot_height):
        arm_radius = min(width, depth)*.43
        wheel = min(arm_radius*.30, foot_height*.69)
        cylinder(' / 中心轴', (0,0,z+foot_height*.58), (.115,.115,foot_height*.81), materials['metal'])
        for index in range(5):
            angle = math.tau*index/5 - math.pi/2
            x, y = math.cos(angle), math.sin(angle)
            box(f' / 支脚 {index+1}', (x*arm_radius*.53,y*arm_radius*.53,z+foot_height*.69),
                (arm_radius*.94,arm_radius*.17,foot_height*.30), materials['black'], .009, yaw=angle)
            cylinder(f' / 脚轮 {index+1}', (x*arm_radius,y*arm_radius,z+wheel/2),
                     (wheel,wheel,wheel*.56), materials['black'], yaw=angle, pitch=math.pi/2)

    shape = item['shape']
    if shape=='wood_armchair' and armchair:
        add_armchair(item, collection, matrix, label_, armchair)
    elif shape=='star_base':
        star_feet(-height/2, height)
    elif shape=='office_chair':
        seat = height*.43-height/2
        seat_thickness = height*.063
        back_height = height*.48
        wheel_height = min(.09, height*.10)
        star_feet(-height/2, wheel_height)
        column_height = seat+height/2 - seat_thickness/2-wheel_height*.84
        cylinder(' / 气压中柱', (0,0,seat-seat_thickness/2-column_height/2), (.056,.056,column_height), materials['metal'])
        box(' / 座椅底架', (0,.015,seat-seat_thickness*.72), (width*.54,depth*.51,seat_thickness*.54), materials['black'], .019)
        upholstery = material if item['material'] in ('black','fabric') else materials['fabric']
        box(' / 软包座垫', (0,-depth*.04,seat), (width*.83,depth*.78,seat_thickness), upholstery, .034, segments=6)
        back_z = height/2-back_height/2-.007
        box(' / 弧面靠背', (0,depth*.28,back_z), (width*.78,depth*.12,back_height), upholstery, .036, pitch=-.11, segments=6)
        box(' / 靠背支撑', (0,depth*.28,seat+height*.075), (width*.42,depth*.12,height*.20), materials['black'], .016, pitch=-.13)
        for sign in (-1,1):
            x = sign*width*.43
            box(f' / 扶手支撑 {sign}', (x,depth*.10,seat+height*.076), (.032,.061,height*.15), materials['black'], .009, pitch=.12)
            box(f' / 扶手软垫 {sign}', (x,-depth*.01,seat+height*.15), (.063,depth*.57,.039), upholstery, .015, segments=5)
    elif shape=='keyboard':
        box(' / 键盘底壳', (0,0,-height*.17), (width,depth,height*.64), materials['black'], .012, segments=5)
        for index, keys in enumerate((14,14,13,12,8)):
            pitches = [1]*keys if index < 4 else [1,1,1,5,1,1,1,1]
            key_width = width*.93/sum(pitches)
            left = -width*.465
            for column, units in enumerate(pitches):
                key_size = units*key_width
                shade = 'black' if column==0 or index==4 and units==1 else 'white'
                box(f' / 第 {index+1} 行键帽 {column+1}', (left+key_size/2,(index-2)*depth*.173,height*.31),
                    (key_size*.88,depth*.144,height*.37), materials[shade], .0025)
                left += key_size
    elif shape in ('speaker','copper_speaker'):
        box(' / 音箱外壳', (0,depth*.025,0), (width,depth*.95,height), material, .015, segments=5)
        box(' / 前障板', (0,-depth*.467,0), (width*.94,depth*.065,height*.94), materials['black'], .011)
        for suffix, z, diameter, cone in (('高音',height*.23,min(width*.43,height*.22),'black'),
                                         ('低音',-height*.19,min(width*.71,height*.42),'copper' if shape=='copper_speaker' else 'black')):
            cylinder(f' / {suffix}环边', (0,-depth*.511,z), (diameter,diameter,depth*.035), materials['black'], pitch=math.pi/2)
            cylinder(f' / {suffix}振膜', (0,-depth*.531,z), (diameter*.75,diameter*.75,depth*.027), materials[cone], pitch=math.pi/2)
            cylinder(f' / {suffix}中心帽', (0,-depth*.547,z), (diameter*.35,diameter*.35,depth*.019), materials[cone], pitch=math.pi/2)
    elif shape=='computer_case':
        box(' / 金属机壳', (0,depth*.035,0), (width,depth*.93,height), material, .021, segments=6)
        box(' / 前面板', (0,-depth*.472,0), (width*.88,depth*.055,height*.91), materials['black'], .008)
        for slot in range(5):
            box(f' / 散热槽 {slot+1}', (0,(slot-2)*depth*.078,height*.499),
                (width*.66,depth*.039,.004), materials['black'], .002)
        box(' / 电源键', (width*.24,-depth*.507,height*.32), (width*.11,.005,height*.035), materials['metal'], .003)
    elif shape=='monitor_screen':
        box(' / 显示面板', (0,0,0), (width,depth,height), materials['screen'], .003)
    elif shape=='mouse':
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16)
        shell = bpy.context.object
        for vertex in shell.data.vertices:
            vertex.co.x *= width/2
            vertex.co.y *= depth/2
            vertex.co.z = max(vertex.co.z,-.52)*height*.63-height*.13
        for poly in shell.data.polygons:
            poly.use_smooth = True
        finish_object(shell, item, label_+' / 曲面外壳', materials['white'], collection, matrix)
        box(' / 按键缝', (0,-depth*.27,height*.24), (.003,depth*.37,.004), materials['black'], .001)
        cylinder(' / 滚轮', (0,-depth*.12,height*.43), (height*.36,height*.36,width*.12), materials['black'], yaw=math.pi/2,pitch=math.pi/2)
    elif shape=='wall' and item['holes']:
        cuts = [(max(-width/2,h['x']-h['width']/2),min(width/2,h['x']+h['width']/2),
                 h['bottom'],min(height,h['bottom']+h['height'])) for h in item['holes']]
        # Split only where necessary so GLB and Godot both preserve physical openings.
        xx = sorted({-width/2,width/2,*[v for cut in cuts for v in cut[:2]]})
        zz = sorted({0,height,*[v for cut in cuts for v in cut[2:]]})
        sequence = 0
        for a,b in zip(xx,xx[1:]):
            for c,d in zip(zz,zz[1:]):
                x,z = (a+b)/2,(c+d)/2
                if any(x0<x<x1 and z0<z<z1 for x0,x1,z0,z1 in cuts):
                    continue
                sequence += 1
                box(f' / 墙段 {sequence}',(x,0,z-height/2),(b-a,depth,d-c))
    elif shape in ('window', 'window_single', 'window_double'):
        rail = min(.055,width*.13,height*.13)
        frame_material = materials['metal'] if item['material']=='glass' else material
        for side in (-1,1):
            box(f' / 竖框 {side}',(side*(width-rail)/2,0,0),(rail,depth,height),frame_material)
            box(f' / 横框 {side}',(0,0,side*(height-rail)/2),(width-2*rail,depth,rail),frame_material)
        if shape == 'window_double':
            box(' / 中竖梃',(0,0,0),(rail,depth,height-2*rail),frame_material)
            for side in (-1,1):
                box(f' / 玻璃 {side}',(side*(width-rail)/4,0,0),
                    ((width-3*rail)/2,min(.009,depth),height-2*rail),materials['glass'])
        else:
            box(' / 玻璃',(0,0,0),(width-rail*2,min(.009,depth),height-2*rail),materials['glass'])
        if shape == 'window' and height > .45:
            box(' / 横梃',(0,0,height*.11),(width-rail*2,depth,rail*1.25),frame_material)
    elif shape=='table':
        thickness = min(.07,height*.19)
        box(' / 桌板',(0,0,height/2-thickness/2),(width,depth,thickness),material,.016)
        for sign in (-1,1):
            box(f' / 端板 {sign}',(0,sign*depth*.40,-thickness/2),
                (width*.89,min(.065,depth*.2),height-thickness),materials['white'],.006)
    elif shape in ('chair','wood_armchair'):
        z = height*.51-height/2
        thickness = min(.10,height*.15)
        box(' / 坐垫',(0,-depth*.04,z),(width*.90,depth*.87,thickness),materials['fabric'],.035)
        box(' / 靠背',(0,depth*.40,(z+height/2)/2),(width*.91,depth*.13,height/2-z),materials['fabric'],.040)
        for x in (-1,1):
            for y in (-1,1):
                leg = min(.049,width*.13,depth*.13)
                box(f' / 椅腿 {x} {y}',(x*width*.37,y*depth*.33,(z-height/2)/2),(leg,leg,z+height/2),materials['dark_wood'],.010)
            if precision!='light':
                box(f' / 扶手 {x}',(x*width*.455,0,z+height*.19),(width*.10,depth*.79,.047),materials['dark_wood'],.012)
    elif shape=='bench':
        box(' / 底座',(0,0,-height*.32),(width,depth,height*.36),materials['oak'],.011)
        box(' / 坐垫',(0,0,-height*.10),(width,depth,height*.11),materials['fabric'],.024)
        box(' / 靠背',(0,depth*.43,height*.19),(width,depth*.15,height*.62),materials['fabric'],.027)
    elif shape=='rib':
        a,b,c=width/2,depth/2,height/2
        u=[(-a,-b,c),(a,-b,c),(a*.3,-b,-c),(-a,b,c),(a,b,c),(a*.3,b,-c)]
        mesh=bpy.data.meshes.new(label_)
        mesh.from_pydata(u,[],[(0,1,2),(5,4,3),(3,4,1,0),(4,5,2,1),(5,3,0,2)])
        mesh.update()
        rib=bpy.data.objects.new(label_,mesh)
        bpy.context.collection.objects.link(rib)
        finish_object(rib,item,label_,material,collection,matrix)
    elif shape=='cylinder':
        cylinder('', (0,0,0), (width,depth,height), material)
    else:
        padded_chair_part = item['category']=='furniture' and any(word in item['label'] for word in ('椅坐垫','椅靠背','椅背','扶手'))
        bevel = .025 if padded_chair_part else .005 if item['category'] in ('fixed','furniture') else 0
        box('',(0,0,0),(width,depth,height),material,bevel,segments=6 if padded_chair_part else 3)


def illumination(scene):
    spec=scene_plan['camera']
    eye, target=Vector(spec['eye']),Vector(spec['target'])
    bpy.ops.object.camera_add(location=eye)
    scene.camera=bpy.context.object
    scene.camera.rotation_euler=(target-eye).to_track_quat('-Z','Y').to_euler()
    scene.camera.data.lens=spec['lens']
    scene.camera.data.clip_start=.03
    floor=next(item for item in scene_plan['items'] if item['category']=='floor')
    center=Vector(floor['center'])
    length=max(floor['size'][:2])
    top=min((item['center'][2] for item in scene_plan['items'] if item['category']=='ceiling'),default=3.22)-.18
    scene.world=bpy.data.worlds.new('日光环境')
    scene.world.use_nodes=True
    scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.76,.83,1,1)
    scene.world.node_tree.nodes['Background'].inputs[1].default_value=.45
    power=max(280,min(1700,length*93))
    for dx,dy,z,energy in ((-.23,.19,top,power),(.25,-.13,top,power*.58),(0,-.43,min(top,2.35),power*.36)):
        pos=center+Vector((dx*length,dy*length,z))
        bpy.ops.object.light_add(type='AREA',location=pos)
        light=bpy.context.object
        light.rotation_euler=(center+Vector((0,0,.6))-pos).to_track_quat('-Z','Y').to_euler()
        light.data.energy=energy
        light.data.shape='DISK'
        light.data.size=max(2,min(6,length*.47))


def render(scene, name, fraction):
    scene.render.resolution_percentage=fraction
    scene.render.filepath=str(out/name)
    bpy.ops.render.render(write_still=True)


status('building')
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.name=scene_plan['title']
scene.unit_settings.system='METRIC'
scene['scale_note']=scene_plan['scale_note']
groups={}
for index,(key,group_name) in enumerate(GROUP_NAMES.items(),1):
    collection=bpy.data.collections.new(f'{index:02d} {group_name}')
    scene.collection.children.link(collection)
    groups[key]=collection
materials={name:surface(name,style,mode=='refine') for name,style in STYLE.items()}
armchair = load_armchair() if any(item['shape']=='wood_armchair' for item in scene_plan['items']) else []
for item in scene_plan['items']:
    add_geometry(item,groups[item['category']],materials,armchair)
illumination(scene)
scene.render.engine='CYCLES'
scene.cycles.samples=14 if precision=='fine' else 10
scene.cycles.use_denoising=True
scene.cycles.max_bounces=5
scene.render.resolution_x=1120
scene.render.resolution_y=840
primary_photo = next(iter(sorted((job/'photos').glob('*.jpg'))),None)
if primary_photo is not None:
    reference = bpy.data.images.load(str(primary_photo))
    photo_x, photo_y = reference.size[:]
    if min(photo_x,photo_y)>0:
        scale = 1120/max(photo_x,photo_y)
        scene.render.resolution_x = max(320,round(photo_x*scale))
        scene.render.resolution_y = max(320,round(photo_y*scale))
    bpy.data.images.remove(reference)
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGB'

bpy.ops.object.select_all(action='DESELECT')
for group in groups.values():
    for item in group.objects:
        item.select_set(True)
bpy.ops.export_scene.gltf(filepath=str(out/'scene.glb'),export_format='GLB',use_selection=True,
                          export_apply=True,export_extras=True,export_hierarchy_full_collections=True)
bpy.ops.object.select_all(action='DESELECT')

if mode=='base':
    status('geometry')
    clay=surface('白模',((.70,.72,.74),.77,None))
    scene.view_layers[0].material_override=clay
    render(scene,'whitebox.png',55)
    scene.view_layers[0].material_override=None
    status('whitebox', file=str(out/'whitebox.png'))
status('rendering')
render(scene,'preview.png',80)
for area in bpy.data.screens['Layout'].areas:
    if area.type=='VIEW_3D':
        area.spaces.active.region_3d.view_perspective='CAMERA'
        area.spaces.active.shading.color_type='MATERIAL'
bpy.ops.file.pack_all()
scene.render.filepath='//preview.png'
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(out/'scene.blend'))
manifest={'title':scene_plan['title'],'scale_note':scene_plan['scale_note'],'spawn':scene_plan['spawn'],
          'camera':scene_plan['camera'], 'quality_log':scene_plan.get('quality_log',[]),
          'provider':scene_plan.get('provider'), 'reference':scene_plan.get('reference'),
          'groups':{group.name:[obj.name for obj in group.objects] for group in groups.values() if group.objects}}
(out/'scene.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
status('complete', preview=str(out/'preview.png'),manifest=manifest)

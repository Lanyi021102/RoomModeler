"""Render a studio cutaway from an existing Blender file, leaving the model intact."""

import json
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


def model_bounds(objects):
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    low = Vector(tuple(min(p[axis] for p in points) for axis in range(3)))
    high = Vector(tuple(max(p[axis] for p in points) for axis in range(3)))
    return low, high


def viewing_axes(plan):
    camera = plan.get('camera')
    if camera:
        eye, target = Vector(camera['eye']), Vector(camera['target'])
        forward = target - eye
    else:
        eye, forward = None, Vector((0, 1, 0))
    forward.z = 0
    if abs(forward.x) < abs(forward.y) * .12:
        forward.x = 0
    if abs(forward.y) < abs(forward.x) * .12:
        forward.y = 0
    if forward.length < .001:
        forward = Vector((0, 1, 0))
    forward.normalize()
    return eye, forward, Vector((forward.y, -forward.x, 0))


def cutaway(objects, items, center, forward):
    by_id = {item['id']: item for item in items}
    for obj in objects:
        item = by_id.get(obj.get('component_id'), {})
        category = item.get('category') or obj.get('category') or obj.get('分类', '')
        if category == 'ceiling' or '天花' in category or '吊顶斜肋' in category:
            obj.hide_render = True
        elif category == 'wall' or '墙体' in category:
            if item:
                angle = math.radians(item['yaw'])
                along = Vector((math.cos(angle), math.sin(angle), 0))
                position = Vector(item['center'])
            else:
                low, high = model_bounds([obj])
                size = high - low
                along = Vector((1, 0, 0)) if size.x >= size.y else Vector((0, 1, 0))
                position = (low + high) / 2
            if abs(along.dot(forward)) > .7 or (position - center).dot(forward) < -.4:
                obj.hide_render = True


def area(name, position, target, energy, size, color):
    bpy.ops.object.light_add(type='AREA', location=position)
    light = bpy.context.object
    light.name = name
    light.visible_camera = False
    light.visible_glossy = False
    light.visible_transmission = False
    light.rotation_euler = (target - position).to_track_quat('-Z', 'Y').to_euler()
    light.data.energy = energy
    light.data.shape = 'DISK'
    light.data.size = size
    light.data.color = color


def studio_lighting(scene, center, eye, windows, scale):
    for light in scene.objects:
        if light.type == 'LIGHT':
            light.hide_render = True
    scene.world = bpy.data.worlds.new('轴测日光')
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes['Background']
    background.inputs[0].default_value = (.68, .81, .99, 1)
    background.inputs[1].default_value = .72
    inside = center + Vector((0, 0, .65))
    if windows:
        window = max(windows, key=lambda item: item['size'][0] * item['size'][2])
        win = Vector(window['center'])
        outward = Vector((win.x - center.x, win.y - center.y, 0)).normalized()
        area('窗外漫射日光', win + outward * .31 + Vector((0, 0, .42)), inside + Vector((-.4, 0, 0)),
             96, max(1.25, window['size'][0] * .87), (1, .92, .80))
        bpy.ops.object.light_add(type='SUN', location=win + outward * .52)
        sun = bpy.context.object
        sun.name = '斜入窗的太阳光'
        sun.rotation_euler = (-outward + Vector((-.20, 0, -.69))).to_track_quat('-Z', 'Y').to_euler()
        sun.data.energy, sun.data.angle, sun.data.color = 1.25, .074, (1, .88, .71)
        area('窗侧漫反射', win - outward * .16 + Vector((0, 0, .23)), inside, 23, 1.25, (.91, .96, 1))
    area('入口反光', eye.lerp(inside, .32) + Vector((0, 0, .47)), inside,
         44 * scale**2, 1.6 * scale, (1, .93, .84))


def main(plan_path, output):
    plan = json.loads(plan_path.read_text(encoding='utf-8')) if plan_path.is_file() else {}
    items = plan.get('items', [])
    scene = bpy.context.scene
    objects = [obj for obj in scene.objects if obj.type in {'MESH', 'CURVE'} and not obj.hide_render]
    low, high = model_bounds(objects)
    floor = max((item for item in items if item['category'] == 'floor'),
                key=lambda item: item['size'][0] * item['size'][1], default=None)
    center = Vector(floor['center']) if floor else Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    distance = max(floor['size'][:2]) if floor else max(high.x - low.x, high.y - low.y)
    eye, forward, right = viewing_axes(plan)
    cutaway(objects, items, center, forward)
    if eye is None:
        eye = center - forward * distance * .55 + Vector((0, 0, 1.45))
    windows = [item for item in items if item['category'] == 'window']
    studio_lighting(scene, center, eye, windows, max(1, distance / 4))

    target = Vector((center.x, center.y, low.z + max(.98, (high.z - low.z) * .34)))
    if floor and abs(center.z) < .2 and 2.3 <= high.z <= 3:
        target.z = .98
    offset = right * .96 - forward * 1.43 + Vector((0, 0, 1.44))
    bpy.ops.object.camera_add(location=target + distance * offset)
    camera = bpy.context.object
    camera.name = '结构拆解相机'
    camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = max(distance * 1.53, (high.z - low.z) * 1.6)
    camera.data.clip_end = max(100, distance * 8)
    scene.camera = camera

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 29
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 5
    scene.render.resolution_x, scene.render.resolution_y = 1080, 940
    scene.render.resolution_percentage = 85
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'None'
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    with TemporaryDirectory(prefix='.overview-', dir=output.parent) as directory:
        temporary = Path(directory) / output.name
        scene.render.filepath = str(temporary)
        bpy.ops.render.render(write_still=True)
        temporary.replace(output)


if __name__ == '__main__':
    main(*map(Path, sys.argv[sys.argv.index('--') + 1:]))

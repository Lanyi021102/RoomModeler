"""Deterministic checks for the editable scene plan."""

import math
from copy import deepcopy
from itertools import combinations


def screen_right(camera):
    dx, dy = (camera['target'][axis] - camera['eye'][axis] for axis in range(2))
    length = math.hypot(dx, dy)
    return (dy / length, -dx / length) if length > .001 else None


def mirrored(scene, right):
    positions = {item['id']: item['center'] for item in scene['items']}
    eye = scene['camera']['eye']
    direction = [target - source for source, target in zip(eye, scene['camera']['target'])]
    distance = math.sqrt(sum(value * value for value in direction))
    projections = []
    for anchor in scene.get('anchors', []):
        if anchor['item_id'] not in positions:
            continue
        offset = [value - origin for value, origin in zip(positions[anchor['item_id']], eye)]
        depth = sum(a * b for a, b in zip(direction, offset)) / distance
        if depth > .15:
            x = (right[0] * offset[0] + right[1] * offset[1]) / depth
            projections.append((anchor['x'], x))
    if len(projections) < 3:
        return False
    agreements = []
    for (source_a, model_a), (source_b, model_b) in combinations(projections, 2):
        source_delta, model_delta = source_a - source_b, model_a - model_b
        if abs(source_delta) >= .12 and abs(model_delta) >= .06:
            agreements.append(source_delta * model_delta > 0)
    reversals = agreements.count(False)
    return reversals >= 2 and reversals / len(agreements) >= .8


def reflect(scene, right):
    eye_x, eye_y = scene['camera']['eye'][:2]

    def point(values, origin_x, origin_y):
        offset = (values[0] - origin_x) * right[0] + (values[1] - origin_y) * right[1]
        return [values[0] - 2 * offset * right[0], values[1] - 2 * offset * right[1], *values[2:]]

    scene['spawn'] = point(scene['spawn'], eye_x, eye_y)
    for item in scene['items']:
        item['center'] = point(item['center'], eye_x, eye_y)
        angle = math.radians(item['yaw'])
        x, y = point([-math.sin(angle), math.cos(angle)], 0, 0)
        item['yaw'] = math.degrees(math.atan2(-x, y))
        for hole in item['holes']:
            hole['x'] = -hole['x']


def attach_windows(items):
    walls = [item for item in items if item['category'] == 'wall' and item['shape'] == 'wall']
    windows = [item for item in items if item['shape'] in ('window', 'window_single', 'window_double')]
    fixes = []
    for window in windows:
        if window['shape'] == 'window' and '双扇落地窗' in window['label']:
            window['shape'] = 'window_double'
            fixes.append(f"将{window['label']}改为左右分扇")
        width, _, height = window['size']
        horizontal = window['center']
        nearby = []
        for wall in walls:
            yaw = math.radians(wall['yaw'])
            if abs(math.sin(math.radians(window['yaw'] - wall['yaw']))) > .17:
                continue
            dx, dy, dz = (a - b for a, b in zip(horizontal, wall['center']))
            x = dx * math.cos(yaw) + dy * math.sin(yaw)
            depth = -dx * math.sin(yaw) + dy * math.cos(yaw)
            bottom = dz + (wall['size'][2] - height) / 2
            if abs(depth) <= .24 and abs(x) + width / 2 <= wall['size'][0] / 2 + .012 and bottom >= -.012 and bottom + height <= wall['size'][2] + .012:
                nearby.append((abs(depth), wall, x, max(0, bottom), yaw, depth))
        if not nearby:
            continue
        _, wall, x, bottom, yaw, depth = min(nearby, key=lambda candidate: candidate[0])
        opening_found = any(abs(hole['x'] - x) < (hole['width'] + width) / 2
                            and abs(hole['bottom'] + hole['height'] / 2 - bottom - height / 2) < (hole['height'] + height) / 2
                            for hole in wall['holes'])
        if not opening_found:
            wall['holes'].append({'x': x, 'bottom': bottom, 'width': width, 'height': height})
            fixes.append(f"补齐{window['label']}对应的墙洞")
        if abs(depth) > wall['size'][1] / 2 + .006:
            window['center'][0] += depth * math.sin(yaw)
            window['center'][1] -= depth * math.cos(yaw)
            fixes.append(f"将{window['label']}对齐墙面")

    duplicate_panes = set()
    for pane in items:
        if pane['category'] != 'window' or pane['material'] != 'glass' or pane['shape'] != 'box':
            continue
        for window in windows:
            if (math.dist(pane['center'], window['center']) < .065
                    and abs(math.sin(math.radians(pane['yaw'] - window['yaw']))) < .12
                    and all(.65 * window['size'][axis] <= pane['size'][axis] <= 1.12 * window['size'][axis] for axis in (0, 2))):
                duplicate_panes.add(pane['id'])
                fixes.append(f"去除{pane['label']}的重叠玻璃")
                break
    return fixes, duplicate_panes


def ground_chairs(items):
    floors = [item for item in items if item['category'] == 'floor']
    fixes = []
    for item in items:
        if item['category'] != 'furniture':
            continue
        label, id_ = item['label'], item['id']
        if item['shape'] == 'chair' and ('坐垫' in label or id_.endswith('_seat')):
            item['shape'] = 'box'
            fixes.append(f"将{label}还原为独立坐垫")
        if item['shape'] in ('box', 'cylinder') and ('五星' in label or '五爪' in label or 'star_base' in id_):
            item['shape'] = 'star_base'
            fixes.append(f"为{label}生成五个支脚和脚轮")
        if item['shape'] not in ('chair', 'office_chair', 'wood_armchair', 'star_base'):
            continue
        x, y, z = item['center']
        candidates = []
        for floor in floors:
            yaw = math.radians(floor['yaw'])
            dx, dy = x - floor['center'][0], y - floor['center'][1]
            if (abs(dx * math.cos(yaw) + dy * math.sin(yaw)) <= floor['size'][0] / 2 + .04
                    and abs(-dx * math.sin(yaw) + dy * math.cos(yaw)) <= floor['size'][1] / 2 + .04):
                candidates.append(floor['center'][2] + floor['size'][2] / 2 + item['size'][2] / 2)
        if candidates:
            target = min(candidates, key=lambda height: abs(height - z))
            if .018 < abs(target - z) < .29:
                item['center'][2] = target
                fixes.append(f"将{label}落到地面")
    return fixes


def detail_desk_devices(items, eye):
    fixes = []
    for item in items:
        if item['category'] not in ('fixed', 'furniture') or item['shape'] != 'box':
            continue
        label = item['label']
        width, depth, height = item['size']
        shape = None
        if '键盘' in label and width > .15 and depth > .05 and height < .09:
            shape = 'keyboard'
        elif '音箱' in label and '支架' not in label and .08 < width < .8 and height > .10:
            shape = 'speaker'
        elif '主机' in label and '底座' not in label and min(width, depth, height) > .09:
            shape = 'computer_case'
        elif '屏幕' in label and '显示器' in label and depth < .065 and height > .16:
            shape = 'monitor_screen'
        elif '鼠标' in label and '垫' not in label and .035 < width < .14 and .05 < depth < .22:
            shape = 'mouse'
        if not shape:
            continue
        item['shape'] = shape
        if shape in ('speaker', 'computer_case'):
            axis = math.radians(item['yaw'])
            dx, dy = (eye[index] - item['center'][index] for index in range(2))
            if dx * math.sin(axis) - dy * math.cos(axis) < 0:
                item['yaw'] = (item['yaw'] + 360) % 360 - 180
        fixes.append(f"细化{label}的独立部件")
    return fixes


def repair_scene(plan):
    scene = deepcopy(plan)
    notes = list(scene.get('quality_log', []))
    right = screen_right(scene['camera'])
    if right and mirrored(scene, right):
        reflect(scene, right)
        notes.append('按原图参照物校正左右方向')
    fixes, duplicate_panes = attach_windows(scene['items'])
    scene['items'] = [item for item in scene['items'] if item['id'] not in duplicate_panes]
    scene['questions'] = [question for question in scene.get('questions', []) if question['item_id'] not in duplicate_panes]
    notes.extend(fixes)
    notes.extend(ground_chairs(scene['items']))
    if scene.get('precision') in ('standard', 'fine'):
        notes.extend(detail_desk_devices(scene['items'], scene['camera']['eye']))
    scene['quality_log'] = list(dict.fromkeys(notes))
    return scene

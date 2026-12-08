import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from analyze import run, validate


def component(id_, category, shape, size, center):
    return {'id': id_, 'label': id_, 'category': category, 'shape': shape, 'size': size,
            'center': center, 'yaw': 0, 'material': 'white', 'holes': []}


def scene(*items, floor_thickness=.15):
    return {
        'title': '房间', 'scale_note': '尺寸为估算',
        'camera': {'eye': [0, -3, 1.6], 'target': [0, 1.5, 1.3], 'lens': 28},
        'spawn': [0, 0, .1],
        'items': [component('floor', 'floor', 'box', [6, 4, floor_thickness], [0, 1, -.075]), *items],
    }


class ComponentDimensionTests(unittest.TestCase):
    def test_thin_glass_preserves_real_thickness(self):
        glass = component('window', 'window', 'window', [1.4, .008, 1.3], [0, 2, 1.5])
        result = validate(scene(glass), 1)
        self.assertEqual(result['items'][1]['size'], glass['size'])
        self.assertEqual(result['scale_note'], '尺寸为估算')

    def test_invalid_axis_uses_component_estimate(self):
        panel = component('panel', 'wall', 'box', [2.1, 0, 2.6], [0, 2, 1.3])
        table = component('table', 'furniture', 'table', [1.45, .7, 120], [1, 0, .4])
        result = validate(scene(panel, table), 1)
        self.assertEqual(result['items'][1]['size'], [2.1, .15, 2.6])
        self.assertEqual(result['items'][2]['size'], [1.45, .7, .75])
        self.assertIn('2 个构件的异常尺寸已估算修正', result['scale_note'])

    def test_ground_stays_at_zero_when_slab_thickness_is_repaired(self):
        panel = component('panel', 'wall', 'box', [2.1, .15, 2.6], [0, 2, 1.3])
        result = validate(scene(panel, floor_thickness=.001), 1)
        floor = result['items'][0]
        self.assertEqual(floor['size'][2], .003)
        self.assertAlmostEqual(floor['center'][2] + floor['size'][2] / 2, 0)


class CodexAnalysisTests(unittest.TestCase):
    def test_fine_analysis_passes_photos_in_order_and_saves_provider(self):
        chair = component('chair', 'furniture', 'chair', [.5, .55, .85], [0, 0, .425])
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'ROOM_CODEX_EXECUTABLE': 'codex'}):
            job = Path(folder)
            (job/'photos').mkdir()
            photos = [job/'photos'/name for name in ['00.jpg', '01.jpg']]
            for photo in reversed(photos):
                photo.touch()
            with patch('analyze.request_codex', return_value=(scene(chair), {})) as send, patch('builtins.print'):
                run(job, 'fine')
            plan = json.loads((job/'scene.json').read_text())
            self.assertEqual(send.call_args.args[2], photos)
            self.assertEqual(send.call_args.args[-1], 'high')
            self.assertEqual((plan['precision'], plan['provider']), ('fine', 'codex'))


if __name__ == '__main__':
    unittest.main()

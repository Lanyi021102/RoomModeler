import unittest
from copy import deepcopy

from quality import mirrored, repair_scene, screen_right
from review import apply_review
from test_analyze import component, scene


class SceneQualityTests(unittest.TestCase):
    def test_reflection_matches_photo_and_preserves_wall_opening(self):
        wall = component('wall', 'wall', 'wall', [6, .15, 2.8], [0, 2, 1.4])
        wall['holes'] = [{'x': -1.0, 'bottom': .7, 'width': 1.0, 'height': 1.3}]
        original = scene(wall,
                         component('window', 'window', 'window', [1, .07, 1.3], [-1, 2, 1.35]),
                         component('table', 'furniture', 'table', [1.2, .55, .75], [0, 1, .375]),
                         component('chair', 'furniture', 'office_chair', [.6, .62, 1.0], [1.3, 1, .5]))
        original['anchors'] = [{'item_id': name, 'x': x} for name, x in [('window', .8), ('table', .5), ('chair', .2)]]
        fixed = repair_scene(original)
        self.assertTrue(mirrored(original, screen_right(original['camera'])))
        self.assertFalse(mirrored(fixed, screen_right(fixed['camera'])))
        self.assertAlmostEqual(fixed['items'][1]['holes'][0]['x'], 1.0)
        self.assertAlmostEqual(fixed['items'][2]['center'][0], 1.0)
        self.assertEqual(fixed, repair_scene(fixed))

    def test_open_window_and_support_office_chair(self):
        wall = component('wall', 'wall', 'wall', [6, .15, 2.8], [0, 2, 1.4])
        window = component('frame', 'window', 'window_single', [1.0, .06, 1.2], [0, 2.01, 1.4])
        pane = component('pane', 'window', 'box', [.95, .008, 1.15], [0, 2.01, 1.4])
        pane['material'] = 'glass'
        chair_base = component('star_base', 'furniture', 'cylinder', [.62, .62, .08], [0, 1, .11])
        fixed = repair_scene(scene(wall, window, pane, chair_base))
        self.assertEqual(len(fixed['items'][1]['holes']), 1)
        self.assertNotIn('pane', {item['id'] for item in fixed['items']})
        self.assertEqual(fixed['items'][-1]['shape'], 'star_base')
        self.assertAlmostEqual(fixed['items'][-1]['center'][2], .04)

    def test_only_applies_targeted_review_changes(self):
        chair = component('chair', 'furniture', 'chair', [.6, .6, 1.0], [1, 1, .5])
        table = component('table', 'furniture', 'table', [1.2, .7, .74], [0, 1, .37])
        original = scene(chair, table)
        edited = deepcopy(chair)
        edited['shape'] = 'office_chair'
        rejected = deepcopy(table)
        rejected['center'][0] += 5
        report = {'changes': [{'replacement': edited, 'reason': '原图为办公椅'},
                              {'replacement': rejected, 'reason': '位置改动过大'}]}
        fixed = apply_review(original, report, 1)
        self.assertEqual(fixed['items'][1]['shape'], 'office_chair')
        self.assertEqual(fixed['items'][2], table)
        self.assertIn('chair：原图为办公椅', fixed['quality_log'])

    def test_double_casement_window_uses_a_vertical_mullion(self):
        window = component('frame', 'window', 'window', [1.0, .06, 2.2], [0, 2, 1.1])
        window['label'] = '白框双扇落地窗'
        fixed = repair_scene(scene(window))
        self.assertEqual(fixed['items'][1]['shape'], 'window_double')
        self.assertEqual(fixed, repair_scene(fixed))

    def test_keyboard_is_detailed_without_mistaking_mouse_pad_for_mouse(self):
        keyboard = component('keys', 'furniture', 'box', [.42, .16, .032], [0, 1, .77])
        keyboard['label'] = '机械键盘'
        pad = component('pad', 'fixed', 'box', [.36, .25, .006], [.5, 1, .75])
        pad['label'] = '鼠标垫'
        original = scene(keyboard, pad)
        original['precision'] = 'fine'
        fixed = repair_scene(original)
        self.assertEqual(fixed['items'][1]['shape'], 'keyboard')
        self.assertEqual(fixed['items'][2], pad)


if __name__ == '__main__':
    unittest.main()

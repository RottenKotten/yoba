import json
import tempfile
import unittest
from pathlib import Path

from borderless.presets import Geometry, Preset, PresetStore, BORDERLESS_BITS, NORMAL_BORDERLESS_BITS
from borderless.presentation import (Projection, StyleDraft, KEEP, SET, CLEAR, BARE, UNCHANGED, MANUAL,
                                    centered, edited_preset, geometry_warning, matching_preset, monitor_index)


class PresentationTests(unittest.TestCase):
    def test_exact_style_modes_preserve_old_masks(self):
        g = Geometry(0, 0, 800, 600)
        for clear, expected in ((0, UNCHANGED), (BORDERLESS_BITS, BARE), (NORMAL_BORDERLESS_BITS, MANUAL)):
            p = Preset('old', g, clear_bits=clear)
            draft = StyleDraft(p)
            self.assertEqual(draft.mode, expected)
            self.assertEqual(draft.masks(), (0, clear))

    def test_manual_draft_survives_mode_changes(self):
        d = StyleDraft(Preset('old', Geometry(0, 0, 800, 600), set_bits=0x02000000, clear_bits=0x00800000))
        self.assertEqual(d.count, 2)
        d.mode = BARE
        self.assertEqual(d.masks(), (0, BORDERLESS_BITS))
        d.mode = UNCHANGED
        self.assertEqual(d.masks(), (0, 0))
        d.mode = MANUAL
        self.assertEqual(d.masks(), (0x02000000, 0x00800000))
        d.operations[0x02000000] = CLEAR
        self.assertEqual(d.masks(), (0, 0x02800000))
        d.operations[0x02000000] = KEEP
        self.assertEqual(d.masks(), (0, 0x00800000))

    def test_search_alias_description_changed_and_reset(self):
        d = StyleDraft(Preset('p', Geometry(0, 0, 100, 100), clear_bits=0x00040000))
        for query in ('sizebox', 'THICKframe', 'размера мышью'):
            self.assertEqual([f.bit for f in d.visible_flags(query, True)], [0x00040000])
        self.assertFalse(d.visible_flags('unknown'))
        self.assertEqual(len(d.visible_flags()), len(d.operations))
        self.assertEqual(d.count, 1)

    def test_center_with_negative_monitor_origin(self):
        window = Geometry(0, 440, 2560, 1440)
        self.assertEqual(centered(window, Geometry(0, 0, 3440, 1440)), Geometry(440, 0, 2560, 1440))
        self.assertEqual(centered(window, Geometry(-3440, 0, 3440, 1440)), Geometry(-3000, 0, 2560, 1440))
        self.assertEqual(centered(Geometry(0, 0, 101, 99), Geometry(0, 0, 100, 100)).x, -1)

    def test_projection_keeps_aspect_and_roundtrips_negative_origin(self):
        p = Projection(Geometry(-3440, -100, 6880, 1540), 190, 90)
        a = p.point(-3440, -100)
        b = p.point(-3340, 0)
        self.assertAlmostEqual(b[0]-a[0], b[1]-a[1])
        x, y = p.unproject(*p.point(-3000, 440))
        self.assertAlmostEqual(x, -3000)
        self.assertAlmostEqual(y, 440)

    def test_monitor_gaps_and_union_warnings(self):
        screens = [Geometry(-200, 0, 100, 100), Geometry(0, 0, 100, 100)]
        self.assertEqual(monitor_index(Geometry(-170, 10, 20, 20), screens), 0)
        self.assertEqual(geometry_warning(Geometry(-170, 10, 20, 20), screens), '')
        self.assertIn('Часть', geometry_warning(Geometry(-120, 10, 40, 20), screens))
        self.assertIn('не пересекается', geometry_warning(Geometry(-80, 10, 40, 20), screens))
        self.assertEqual(geometry_warning(Geometry(0, 0, 100, 100), [screens[1], screens[1]]), '')

    def test_live_matches_ignore_unrequested_style_bits_and_prefer_last(self):
        g = Geometry(0, 0, 800, 600)
        a, b = Preset('A', g, clear_bits=BORDERLESS_BITS), Preset('B', g, clear_bits=BORDERLESS_BITS)
        self.assertEqual(matching_preset([a, b], g, 0x12000001), a.id)
        self.assertEqual(matching_preset([a, b], g, 0x12000001, b.id), b.id)
        self.assertIsNone(matching_preset([a, b], g, BORDERLESS_BITS))
        self.assertIsNone(matching_preset([a, b], Geometry(0, 0, 799, 600), 0))

    def test_unknown_json_fields_survive_editing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'presets.json'
            payload = {'version': 1, 'future': {'a': 2}, 'presets': [
                {'id': 'old', 'name': 'Old', 'set_bits': 0x02000000, 'clear_bits': NORMAL_BORDERLESS_BITS,
                 'geometry': {'x': 0, 'y': 0, 'width': 800, 'height': 600, 'units': 'physical'},
                 'plugin': {'opaque': [1, 2, 3]}}]}
            path.write_text(json.dumps(payload), encoding='utf-8')
            store = PresetStore(path)
            old = store.load()[0]
            edited = edited_preset(old, 'Renamed', old.geometry, StyleDraft(old))
            store.save([edited])
            saved = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(saved['future'], payload['future'])
            self.assertEqual(saved['presets'][0]['plugin'], payload['presets'][0]['plugin'])
            self.assertEqual(saved['presets'][0]['geometry']['units'], 'physical')
            self.assertEqual(saved['presets'][0]['clear_bits'], NORMAL_BORDERLESS_BITS)
            self.assertEqual(store.load()[0], edited)

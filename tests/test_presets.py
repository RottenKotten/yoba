import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from borderless.presets import (BORDERLESS_BITS, STYLE_FLAGS, Geometry, Preset, PresetStore,
                               default_presets, import_profiles)


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.desktop = Geometry(-1920, -200, 5360, 1640)
        self.geometry = Geometry(0, 0, 800, 600)

    def test_three_states_preserve_unknown_bits(self):
        original = 0x10000001 | BORDERLESS_BITS
        preset = Preset('Окно', self.geometry, set_bits=0x02000000, clear_bits=BORDERLESS_BITS)
        self.assertEqual(preset.style_for(original), 0x12000001)
        self.assertEqual(Preset('Без изменений', self.geometry).style_for(original), original)

    def test_conflicting_masks_rejected(self):
        with self.assertRaises(ValueError):
            Preset('Конфликт', self.geometry, 0x00800000, 0x00800000).validate()

    def test_incompatible_window_types_rejected_against_actual_style(self):
        with self.assertRaises(ValueError):
            Preset('Дочернее', self.geometry, set_bits=0x40000000).style_for(0x80000000)

    def test_minimize_maximize_conflict(self):
        with self.assertRaises(ValueError):
            Preset('Конфликт', self.geometry, set_bits=0x21000000).style_for(0)

    def test_nonoverlapping_flag_rows(self):
        self.assertEqual(len({flag.bit for flag in STYLE_FLAGS}), len(STYLE_FLAGS))
        self.assertTrue(all(flag.bit & (flag.bit - 1) == 0 for flag in STYLE_FLAGS))
        self.assertTrue(all(flag.tooltip.startswith('Лучше не трогай: ') for flag in STYLE_FLAGS if flag.advanced))

    def test_negative_coordinates_and_full_desktop_allowed(self):
        Geometry(-1920, -200, 1920, 1080).validate(self.desktop)
        self.desktop.validate(self.desktop)

    def test_invalid_geometry(self):
        for g in (Geometry(0, 0, 0, 100), Geometry(0, 0, -1, 100), Geometry(0, 0, 5361, 100),
                  Geometry(0, 0, 100, 1641), Geometry(0, 0, True, 20), Geometry(2**40, 0, 100, 100)):
            with self.subTest(g=g), self.assertRaises(ValueError):
                g.validate(self.desktop)

    def test_offset_does_not_change_size_limit(self):
        Geometry(0, 440, 2560, 1440).validate(Geometry(0, 0, 3440, 1440))

    def test_defaults_use_monitor_positions(self):
        screens = [Geometry(0, 0, 3440, 1440), Geometry(-1920, -200, 1920, 1080)]
        presets = default_presets(screens, self.desktop)
        self.assertEqual([p.geometry for p in presets], [*screens, self.desktop])
        self.assertTrue(all(p.clear_bits & BORDERLESS_BITS == BORDERLESS_BITS for p in presets))
        self.assertEqual(len(default_presets(screens, self.desktop, True)), 4)

    def test_store_roundtrip_and_atomic_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PresetStore(Path(directory) / 'presets.json')
            old = Preset('Русское имя', self.geometry)
            store.save([old])
            self.assertEqual(store.load(), [old])
            self.assertIn('Русское имя', store.path.read_text(encoding='utf-8'))
            with patch('borderless.presets.os.replace', side_effect=OSError('write failed')):
                with self.assertRaises(OSError):
                    store.save([Preset('Новое', self.geometry)])
            self.assertEqual(store.load(), [old])
            self.assertFalse(store.path.with_suffix('.tmp').exists())

    def test_malformed_file_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PresetStore(Path(directory) / 'presets.json')
            for payload in ('{broken', '{"version": 7, "presets": []}',
                            '{"version": 1, "presets": [null]}'):
                store.path.write_text(payload, encoding='utf-8')
                with self.assertRaises(ValueError):
                    store.load()
                self.assertEqual(store.path.read_text(encoding='utf-8'), payload)

    def test_duplicate_ids_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PresetStore(Path(directory) / 'presets.json')
            p = Preset('Один', self.geometry)
            with self.assertRaises(ValueError):
                store.save([p, p])

    def test_import_legacy_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profiles.ini'
            path.write_text('[Игра]\nx=0\ny=440\nwidth=2560\nheight=1440\n', encoding='utf-8')
            result = import_profiles(path)
            self.assertEqual(result[0].geometry, Geometry(0, 440, 2560, 1440))
            # Import retains geometry even when the monitor is currently smaller.
            path.write_text('[Broken]\nx=0\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                import_profiles(path)


if __name__ == '__main__':
    unittest.main()

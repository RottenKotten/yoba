"""Presets and geometry validation, independent of Windows and the GUI."""

import configparser
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import uuid4
from .strings import text


@dataclass(frozen=True)
class StyleFlag:
    name: str
    bit: int
    explanation: str
    advanced: bool = False

    @property
    def tooltip(self):
        return (text('style.warning') if self.advanced else '') + text('style.' + self.name)


# Independent bits only: CAPTION = BORDER | DLGFRAME; aliases share a row.
STYLE_FLAGS = (
    StyleFlag('WS_BORDER', 0x00800000, ''),
    StyleFlag('WS_DLGFRAME', 0x00400000, ''),
    StyleFlag('WS_THICKFRAME / WS_SIZEBOX', 0x00040000, ''),
    StyleFlag('WS_SYSMENU', 0x00080000, ''),
    StyleFlag('WS_MINIMIZEBOX / WS_GROUP', 0x00020000, ''),
    StyleFlag('WS_MAXIMIZEBOX / WS_TABSTOP', 0x00010000, ''),
    StyleFlag('WS_HSCROLL', 0x00100000, ''),
    StyleFlag('WS_VSCROLL', 0x00200000, ''),
    StyleFlag('WS_CLIPCHILDREN', 0x02000000, '', True),
    StyleFlag('WS_CLIPSIBLINGS', 0x04000000, '', True),
    StyleFlag('WS_VISIBLE', 0x10000000, '', True),
    StyleFlag('WS_DISABLED', 0x08000000, '', True),
    StyleFlag('WS_MINIMIZE / WS_ICONIC', 0x20000000, '', True),
    StyleFlag('WS_MAXIMIZE', 0x01000000, '', True),
    StyleFlag('WS_POPUP', 0x80000000, '', True),
    StyleFlag('WS_CHILD / WS_CHILDWINDOW', 0x40000000, '', True),
)
KNOWN_STYLE_BITS = sum(flag.bit for flag in STYLE_FLAGS)
BORDERLESS_BITS = 0x00C40000
NORMAL_BORDERLESS_BITS = BORDERLESS_BITS | 0x21000000


@dataclass(frozen=True)
class Geometry:
    x: int
    y: int
    width: int
    height: int

    def validate(self, desktop):
        if any(type(v) is not int for v in asdict(self).values()):
            raise ValueError(text('error.geometry_integers'))
        if self.width <= 0 or self.height <= 0:
            raise ValueError(text('error.positive_geometry'))
        if self.width > desktop.width or self.height > desktop.height:
            raise ValueError(text('error.desktop_size', width=desktop.width, height=desktop.height))
        if not all(-(2**31) <= value < 2**31 for value in (self.x, self.y, self.x + self.width, self.y + self.height)):
            raise ValueError(text('error.coordinate_range'))


@dataclass(frozen=True)
class Preset:
    name: str
    geometry: Geometry
    set_bits: int = 0
    clear_bits: int = 0
    id: str = field(default_factory=lambda: uuid4().hex)
    extra: dict = field(default_factory=dict)
    geometry_extra: dict = field(default_factory=dict)

    def validate(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError(text('error.preset_name'))
        if not isinstance(self.id, str) or not self.id:
            raise ValueError(text('error.preset_id'))
        for mask in (self.set_bits, self.clear_bits):
            if type(mask) is not int or mask < 0 or mask & ~KNOWN_STYLE_BITS:
                raise ValueError(text('error.unknown_style'))
        if self.set_bits & self.clear_bits:
            raise ValueError(text('error.conflicting_style'))
        if any(type(v) is not int for v in asdict(self.geometry).values()):
            raise ValueError(text('error.preset_geometry_integers'))
        if self.geometry.width <= 0 or self.geometry.height <= 0:
            raise ValueError(text('error.preset_positive_size'))

    def style_for(self, original):
        self.validate()
        style = ((original | self.set_bits) & ~self.clear_bits) & 0xFFFFFFFF
        if style & 0xC0000000 == 0xC0000000:
            raise ValueError(text('error.child_popup'))
        if style & 0x21000000 == 0x21000000:
            raise ValueError(text('error.min_max'))
        return style


def default_presets(monitors, desktop, test_presets=False):
    result = [Preset(text('presets.monitor', index=i, width=g.width, height=g.height), g, clear_bits=NORMAL_BORDERLESS_BITS)
              for i, g in enumerate(monitors, 1)]
    if len(monitors) > 1:
        result.append(Preset(text('presets.all_monitors'), desktop, clear_bits=NORMAL_BORDERLESS_BITS))
    if test_presets:
        result.append(Preset(text('presets.test'), Geometry(0, 440, 2560, 1440), clear_bits=NORMAL_BORDERLESS_BITS))
    return result


class PresetStore:
    def __init__(self, path):
        self.path = Path(path)
        self.extra = {}

    def load(self):
        data = json.loads(self.path.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('presets'), list):
            raise ValueError(text('error.preset_format'))
        result = []
        try:
            for item in data['presets']:
                rectangle = item['geometry']
                preset = Preset(name=item['name'], geometry=Geometry(**{k: rectangle[k] for k in ('x', 'y', 'width', 'height')}),
                                set_bits=item['set_bits'], clear_bits=item['clear_bits'], id=item['id'],
                                extra={k: v for k, v in item.items() if k not in ('name', 'geometry', 'set_bits', 'clear_bits', 'id')},
                                geometry_extra={k: v for k, v in rectangle.items() if k not in ('x', 'y', 'width', 'height')})
                preset.validate()
                result.append(preset)
        except (KeyError, TypeError) as exc:
            raise ValueError(text('error.preset_corrupt')) from exc
        if len({p.id for p in result}) != len(result):
            raise ValueError(text('error.preset_ids_duplicate'))
        self.extra = {k: v for k, v in data.items() if k not in ('version', 'presets')}
        return result

    def save(self, presets):
        for preset in presets:
            preset.validate()
        if len({p.id for p in presets}) != len(presets):
            raise ValueError(text('error.preset_ids_duplicate'))
        records = [{**p.extra, 'name': p.name, 'id': p.id,
                    'geometry': {**p.geometry_extra, **asdict(p.geometry)},
                    'set_bits': p.set_bits, 'clear_bits': p.clear_bits} for p in presets]
        data = json.dumps({**self.extra, 'version': 1, 'presets': records}, ensure_ascii=False, indent=2)
        temp = self.path.with_suffix('.tmp')
        try:
            temp.write_text(data + '\n', encoding='utf-8')
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)


def import_profiles(path):
    config = configparser.ConfigParser(interpolation=None)
    with Path(path).open(encoding='utf-8-sig') as stream:
        config.read_file(stream)
    result = []
    for section in config.sections():
        try:
            g = Geometry(*(config.getint(section, key) for key in ('x', 'y', 'width', 'height')))
            unknown = {k: v for k, v in config[section].items() if k not in ('x', 'y', 'width', 'height')}
            p = Preset(section, g, clear_bits=NORMAL_BORDERLESS_BITS,
                       extra={'legacy_ini': unknown} if unknown else {})
            p.validate()
            result.append(p)
        except (ValueError, configparser.Error) as exc:
            raise ValueError(text('error.profile', section=section, error=exc)) from exc
    return result

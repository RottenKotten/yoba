"""Pure presentation rules shared by the UI and regression tests."""

from dataclasses import dataclass, replace

from .presets import BORDERLESS_BITS, STYLE_FLAGS, Geometry
from .strings import text

KEEP, SET, CLEAR = 0, 1, 2
BARE, UNCHANGED, MANUAL = 'bare', 'unchanged', 'manual'


class StyleDraft:
    def __init__(self, preset):
        self.operations = {f.bit: SET if preset.set_bits & f.bit else CLEAR if preset.clear_bits & f.bit else KEEP
                           for f in STYLE_FLAGS}
        self.mode = (UNCHANGED if (preset.set_bits, preset.clear_bits) == (0, 0) else
                     BARE if (preset.set_bits, preset.clear_bits) == (0, BORDERLESS_BITS) else MANUAL)

    @property
    def count(self):
        return sum(operation != KEEP for operation in self.operations.values())

    def masks(self):
        if self.mode == UNCHANGED:
            return 0, 0
        if self.mode == BARE:
            return 0, BORDERLESS_BITS
        return (sum(bit for bit, operation in self.operations.items() if operation == SET),
                sum(bit for bit, operation in self.operations.items() if operation == CLEAR))

    def visible_flags(self, query='', changed_only=False):
        words = query.casefold().split()
        return [f for f in STYLE_FLAGS if (not changed_only or self.operations[f.bit] != KEEP)
                and all(word in (f.name + ' ' + f.tooltip).casefold() for word in words)]


def edited_preset(original, name, geometry, draft):
    set_bits, clear_bits = draft.masks()
    result = replace(original, name=name.strip(), geometry=geometry, set_bits=set_bits, clear_bits=clear_bits)
    result.validate()
    result.style_for(0)
    return result


def matching_preset(presets, geometry, style, preferred=None):
    matches = [p for p in presets if p.geometry == geometry
               and style & p.set_bits == p.set_bits and style & p.clear_bits == 0]
    return next((p.id for p in matches if p.id == preferred), matches[0].id if matches else None)


def intersection(a, b):
    left, top = max(a.x, b.x), max(a.y, b.y)
    right, bottom = min(a.x + a.width, b.x + b.width), min(a.y + a.height, b.y + b.height)
    return Geometry(left, top, max(0, right-left), max(0, bottom-top))


def monitor_index(geometry, monitors):
    def score(m):
        overlap = intersection(geometry, m)
        distance = (geometry.x + geometry.width/2 - m.x - m.width/2)**2 + (geometry.y + geometry.height/2 - m.y - m.height/2)**2
        return overlap.width * overlap.height, -distance
    return max(range(len(monitors)), key=lambda i: score(monitors[i]))


def monitor_indices(geometry, monitors):
    intersected = [i for i, m in enumerate(monitors) if intersection(geometry, m).width * intersection(geometry, m).height]
    return intersected or [monitor_index(geometry, monitors)]


def centered(geometry, monitor):
    return replace(geometry, x=monitor.x + (monitor.width-geometry.width)//2,
                   y=monitor.y + (monitor.height-geometry.height)//2)


def geometry_warning(g, monitors):
    """Union coverage, including gaps and overlapping/cloned display rectangles."""
    pieces = [intersection(g, m) for m in monitors]
    pieces = [p for p in pieces if p.width and p.height]
    if not pieces:
        return text('presentation.outside')
    xs = sorted({x for p in pieces for x in (p.x, p.x+p.width)})
    covered = 0
    for left, right in zip(xs, xs[1:]):
        intervals = sorted((p.y, p.y+p.height) for p in pieces if p.x <= left and p.x+p.width >= right)
        end, total = None, 0
        for start, stop in intervals:
            total += max(0, stop - max(start, end if end is not None else start))
            end = max(stop, end if end is not None else stop)
        covered += (right-left) * total
    return text('presentation.partial') if covered < g.width*g.height else ''


@dataclass(frozen=True)
class Projection:
    bounds: Geometry
    width: float
    height: float
    padding: float = 5

    @property
    def scale(self):
        return min((self.width-2*self.padding)/self.bounds.width,
                   (self.height-2*self.padding)/self.bounds.height)

    def point(self, x, y):
        return ((self.width-self.bounds.width*self.scale)/2 + (x-self.bounds.x)*self.scale,
                (self.height-self.bounds.height*self.scale)/2 + (y-self.bounds.y)*self.scale)

    def rect(self, g):
        return self.point(g.x, g.y), self.point(g.x+g.width, g.y+g.height)

    def unproject(self, x, y):
        origin = self.point(self.bounds.x, self.bounds.y)
        return (self.bounds.x+(x-origin[0])/self.scale, self.bounds.y+(y-origin[1])/self.scale)

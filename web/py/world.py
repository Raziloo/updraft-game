"""Original levels, built from code: Cloud Harbour (skirmish, ring race), The Long Drop (time run) and Chalk Sound (skirmish)."""
from math import sin, cos, tan, pi, sqrt, atan2, radians, degrees, hypot
from physics import Brush, Collider, GRAVITY, HULLS

CORAL, TEAL, MUSTARD = (.84, .25, .17), (.07, .50, .53), (.90, .64, .17)
CREAM, TIMBER, DARKWOOD = (.95, .90, .79), (.68, .50, .34), (.34, .22, .16)
BRASS, SLATE = (.78, .58, .27), (.24, .28, .34)
PLUM = (.45, .20, .36)
SAIL, WOOD, PAINT, CLOTH, GLOW, STONE, ROCK = range(7)       # shader materials
SLOPE, SLAB = 7, 8                           # chalk-white ramp skin, cast concrete
GRANITE, STEEL = (.62, .58, .52), (.36, .38, .40)
TEAM_COLOR = (CORAL, TEAL)
RW, RH = 230.0, 400.0                       # ramp half width and height


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


class Ramp:
    """Prism ramp following `path` (apex points). Either side can be surfed."""

    def __init__(self, path, color, w=RW, h=RH):
        self.path, self.w, self.h = path, w, h
        self.perp = []
        n = len(path)
        for i in range(n):
            a, b = path[max(0, i - 1)], path[min(n - 1, i + 1)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            ln = sqrt(dx * dx + dy * dy)
            self.perp.append((dy / ln, -dx / ln))      # points to the rider's right
        self.brushes = []
        dirs, dist = [], [0.0]
        for p, q in zip(path, path[1:]):
            d = [q[k] - p[k] for k in range(3)]
            ln = sqrt(sum(c * c for c in d))
            dirs.append([c / ln for c in d])
            dist.append(dist[-1] + ln)
        # One solid per side, with truly flat faces: neighbouring pieces meet exactly
        # where their face planes intersect, so there are no lips to catch on.
        for side in (1, -1):
            slope, norm = [], []
            for dx, dy, dz in dirs:
                k = sqrt(dx * dx + dy * dy)
                e = (dy / k * w * side, -dx / k * w * side, -h)
                c = _cross((dx, dy, dz), e)
                ln = sqrt(sum(v * v for v in c)) * (1 if c[2] > 0 else -1)
                slope.append(e)
                norm.append([v / ln for v in c])
            edge = [slope[0]]
            for i in range(1, len(dirs)):
                c = _cross(norm[i - 1], norm[i])
                edge.append([v * -h / c[2] for v in c] if abs(c[2]) > 1e-4 else slope[i])
            edge.append(slope[-1])
            for i, (dx, dy, dz) in enumerate(dirs):
                pts, uv = [], {}
                for j in (i, i + 1):
                    x, y, z = path[j]
                    e = edge[j]
                    for ex, ey, ez, v in ((0, 0, 0, 1.0), (e[0], e[1], -h, 0.0), (0, 0, -h, 0.0)):
                        pt = (float(x + ex), float(y + ey), float(z + ez))
                        pts.append(pt)
                        uv[pt] = (dist[j], v)
                k = sqrt(dx * dx + dy * dy)
                br = Brush(pts, color, SAIL, uv)
                br.loosen()
                br.draw = []
                for f in br.faces:                # hide the internal faces
                    nx, ny, nz = f[0]
                    along = (nx * dx + ny * dy) / k
                    across = (nx * dy - ny * dx) / k * side
                    if abs(nz) < .02 and (across < -.7 or (along > .7 and i < len(dirs) - 1) or
                                          (along < -.7 and i > 0)):
                        continue
                    br.draw.append(f)
                self.brushes.append(br)
                if i:
                    self._join(self.brushes[-2], br, path[i], norm[i - 1], norm[i], edge[i], dirs[i])

    @staticmethod
    def _join(prev, cur, p, n1, n2, e, d):
        """Place both collision caps where the *hull-expanded* faces really cross."""
        k = sqrt(e[0] ** 2 + e[1] ** 2)
        cx, cy = e[1] / k, -e[0] / k                       # horizontal, across the edge
        if cx * d[0] + cy * d[1] > 0:
            cx, cy = -cx, -cy                              # pointing back up the ramp
        convex = sum(a * b for a, b in zip(n1, d)) < 0
        det = n1[0] * n2[1] - n1[1] * n2[0]
        for hull, (hx, hy, hz) in enumerate(HULLS):
            s1, s2 = (abs(n[0]) * hx + abs(n[1]) * hy + abs(n[2]) * hz for n in (n1, n2))
            shift = 0.0
            if abs(det) > 1e-5:
                ox, oy = (s1 * n2[1] - s2 * n1[1]) / det, (n1[0] * s2 - n2[0] * s1) / det
                shift = max(-40.0, min(40.0, cx * ox + cy * oy))
            at = cx * p[0] + cy * p[1] + shift
            cur.set_cap(hull, cx, cy, at + (-1.0 if convex else 6.0))
            prev.set_cap(hull, -cx, -cy, -at + 6.0)

    def line(self, side, frac=.6):
        """Riding line along one side (+1 right, -1 left)."""
        off = self.w * frac + 16
        return [(x + rx * off * side, y + ry * off * side, z - self.h * frac)
                for (x, y, z), (rx, ry) in zip(self.path, self.perp)]


class World:
    def __init__(self, name):
        self.name = name
        self.brushes, self.ramps, self.tubes, self.balls, self.kites = [], [], [], [], []
        self.pads, self.pickups, self.rings = [], [], []
        self.spawns = ([], [])
        self.routes = ([], [])
        self.nodes = []
        self.kill_z = -1100.0
        self.finish = None
        self.towers, self.gates, self.rocks = [], [], []
        self.loops = []              # rides that start at a tower's cannon
        self.tours = []              # complete timed-run plans for the pilot
        self.lap_gates = []

    def done(self):
        self.col = Collider(self.brushes)
        return self

    # --- construction helpers; `r` is a half-turn flag so both teams get the same side
    def box(self, x0, y0, z0, x1, y1, z1, color, mat=WOOD, solid=True, r=False):
        s = -1 if r else 1
        self.brushes.append(Brush([(s * x, s * y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)],
                                  color, mat, solid=solid))

    def disc(self, x, y, top, radius, thick, color, mat=WOOD, sides=12, low=None, solid=True):
        low = radius if low is None else low
        pts = []
        for i in range(sides):
            a = 2 * pi * (i + .5) / sides
            pts += [(x + cos(a) * radius, y + sin(a) * radius, top),
                    (x + cos(a) * low, y + sin(a) * low, top - thick)]
        self.brushes.append(Brush(pts, color, mat, solid=solid))

    def ramp(self, path, color, w=RW, h=RH):
        rp = Ramp(path, color, w, h)
        self.ramps.append(rp)
        self.brushes += rp.brushes
        for a, b in zip(path, path[1:]):
            self.tubes.append((a, b, 5, 5, CREAM))
        return rp

    def rock(self, x, y, top, radius, depth, solid=True):
        """Craggy underside of an island: a hidden solid plus a rough visible shell."""
        if solid:
            self.disc(x, y, top, radius * .97, depth, GRANITE, ROCK, 12, low=radius * .12)
            self.brushes[-1].draw = []
        self.rocks.append((x, y, top, radius, depth))

    def panel(self, x, y, ang, near, thick, half, z0, z1, color, mat, solid=True):
        """Upright slab facing outward at angle `ang`, `near` units from (x, y)."""
        c, s = cos(ang), sin(ang)
        pts = [(x + c * r - s * t * (1 + (r - near) / near), y + s * r + c * t * (1 + (r - near) / near), z)
               for r in (near, near + thick) for t in (-half, half) for z in (z0, z1)]
        self.brushes.append(Brush(pts, color, mat, solid=solid))

    def tower(self, x, y, z0, z1, balcony, color, targets):
        """Hollow tower. Wind inside lifts riders to a cannon on the roof, which fires them
        at one of `targets`: (label, landing point, flight time)."""
        A, H = 210.0, 210 * tan(pi / 8)
        for i in range(8):
            a = i * pi / 4
            spans = [(z0, z1)] if i % 2 else [(z0 + 170, balcony), (balcony + 300, z1)]
            for lo, hi in spans:
                self.panel(x, y, a, A, 28, H, lo, hi, GRANITE, STONE)
            if not i % 2:
                for zz in (z0 + 170, balcony + 300):                # lintels
                    self.panel(x, y, a, A + 26, 16, H * .84, zz, zz + 26, color, PAINT, False)
            self.panel(x, y, a, 236, 170, 236 * tan(pi / 8), balcony - 24, balcony, TIMBER, WOOD)
            self.panel(x, y, a, 236, 90, 236 * tan(pi / 8), balcony - 60, balcony - 24, STEEL, PAINT, False)
            if i % 2:
                self.panel(x, y, a, 388, 16, 388 * tan(pi / 8) * .92, balcony, balcony + 44, color, PAINT)
            z = z0 + 420
            while z < z1 - 100:                                     # string courses and lamps
                if abs(z - balcony - 100) > 280:
                    self.panel(x, y, a, A + 24, 12, H * 1.02, z, z + 34, GRANITE, STONE, False)
                    if i % 2:
                        self.panel(x, y, a, A - 5, 5, 16, z + 60, z + 120, (1, .72, .38), GLOW, False)
                z += 420
            self.panel(x, y, a, A + 4, 60, H * 1.06, z1 - 50, z1 + 36, color, PAINT)
            b = a + pi / 8
            self.tubes.append(((x + cos(b) * 300, y + sin(b) * 300, z0), (x + cos(b) * 240, y + sin(b) * 240, z1 - 40),
                               22, 13, GRANITE, STONE, 8))
        t = dict(x=x, y=y, z0=z0, z1=z1, r=205.0, rise=950.0, color=color, balcony=balcony, targets=targets, yaw=0.0)
        self.towers.append(t)
        return t

    def balloon(self, x, y, z, radius, c1, c2, anchor_z, spread):
        """Patchwork balloon holding something up by four ropes."""
        self.balls.append((x, y, z, radius, c1, c2))
        for i in range(4):
            a = pi / 4 + i * pi / 2
            self.tubes.append(((x + cos(a) * spread, y + sin(a) * spread, anchor_z),
                               (x + cos(a) * radius * .55, y + sin(a) * radius * .55, z - radius * .8), 4, 4, CREAM))


def _half(p, r):
    return (-p[0], -p[1], p[2]) if r else p


def launch(src, dst, vz):
    """Velocity that carries a body from src to dst given an upward speed."""
    dz = dst[2] - src[2]
    t = (vz + sqrt(max(0.0, vz * vz - 2 * GRAVITY * dz))) / GRAVITY
    return ((dst[0] - src[0]) / t, (dst[1] - src[1]) / t, vz)



def shot(src, dst, t):
    """Velocity that lands a body on dst exactly t seconds after leaving src."""
    return ((dst[0] - src[0]) / t, (dst[1] - src[1]) / t, (dst[2] - src[2]) / t + GRAVITY * t / 2)


def spin(p, a, o=(0, 0)):
    c, s = cos(a), sin(a)
    return (o[0] + p[0] * c - p[1] * s, o[1] + p[0] * s + p[1] * c, p[2])


def arc(path, head, radius, turn, grade, step=6.0):
    """Extend path along a circular arc (turn in degrees, + is left). Returns the new heading."""
    n = max(1, round(abs(turn) / step))
    d = turn / n
    chord = 2 * radius * sin(radians(abs(d)) / 2)
    for _ in range(n):
        x, y, z = path[-1]
        a = radians(head + d / 2)
        path.append((x + cos(a) * chord, y + sin(a) * chord, z + grade * chord))
        head += d
    return head


def straight(path, head, length, grade, n=1):
    for _ in range(n):
        x, y, z = path[-1]
        a = radians(head)
        path.append((x + cos(a) * length / n, y + sin(a) * length / n, z + grade * length / n))


def carousel(x, y, phi, z, big, small, first, sweep, tail, start=560):
    """On-ramp heading straight out from a tower, folding into a circle around it."""
    d = sqrt((big - small) ** 2 - small ** 2)
    a = radians(phi)
    path = [(x + cos(a) * start, y + sin(a) * start, z)]
    straight(path, phi, d - start, first, 2)
    head = arc(path, phi, small, 90 + degrees(atan2(small, d)), first)
    head = arc(path, head, big, sweep[0], sweep[1])
    for r, t, g in tail:
        head = arc(path, head, r, t, g)
    return path, head


def cloud_harbour():
    w = World('Cloud Harbour')
    Z = 4360                                              # launch dock height
    for team in (0, 1):
        r, c = bool(team), TEAM_COLOR[team]
        f = lambda *p: _half(p, r)
        w.box(-560, -14000, Z - 80, 560, -13200, Z, TIMBER, WOOD, r=r)
        w.box(-575, -14015, Z - 120, 575, -13185, Z - 80, STEEL, PAINT, r=r)
        bx, by, _ = f(0, -13600, 0)
        w.rocks.append((bx, by, Z - 118, 520, 520))
        w.box(-560, -14030, Z - 120, 560, -14000, Z + 170, c, PAINT, r=r)
        for sx in (-1, 1):
            a, b = sorted((sx * 560, sx * 590))
            w.box(a, -14030, Z - 120, b, -13420, Z + 60, c, PAINT, r=r)
            for yy in (-13990, -13450):
                w.tubes.append((f(sx * 540, yy, Z), f(sx * 540, yy, Z + 330), 9, 9, STEEL))
            w.box(sx * 380 - 60, -13960, Z, sx * 380 + 60, -13840, Z + 70, MUSTARD, PAINT, r=r)
        for i in range(8):
            x0 = -560 + i * 140
            w.box(x0, -14010, Z + 322, x0 + 140, -13440, Z + 334, c if i % 2 else CREAM, CLOTH, r=r)
        bx, by, _ = f(0, -13700, 0)
        w.balloon(bx, by, Z + 1150, 520, c, CREAM, Z + 330, 520)
        for i in range(8):
            w.spawns[team].append((*f(-330 + (i % 4) * 220, -13760 + (i // 4) * 130, Z + 37), 270 if r else 90))

        # two lanes of five ramps
        def flat(x, pts):
            return [f(x, y, z) for y, z in pts]

        def bulge(x, amp, y0, y1, z0, z1, n=10):
            return [f(x + amp * sin(pi * i / n) ** 2, y0 + (y1 - y0) * i / n, z0 + (z1 - z0) * i / n) for i in range(n + 1)]
        last = [(-3420, E0), (-2950, E0 - 130), (-2500, E0 - 210), (-2050, E0 - 240)]
        right = [flat(330, [(-13120, 4300), (-11100, 3620)]),
                 flat(330, [(-10680, B0), (-10200, B0 - B1 * .42), (-9500, B0 - B1 * .62), (-8560, B0 - B1)]),
                 flat(330, [(-8120, C0), (-6000, C1)]), flat(330, [(-5560, D0), (-3900, D1)]), flat(330, last)]
        left = [flat(-330, [(-13120, 4300), (-11100, 3620)]), bulge(-330, -BA, -10680, -8560, B0, B0 - B1),
                flat(-330, [(-8120, C0), (-6000, C1)]), bulge(-330, -60, -5560, -3900, D0, D1), flat(-330, last)]
        for lane, x in ((right, 330), (left, -330)):
            rs = [w.ramp(p, k) for p, k in zip(lane, (c, CREAM, c, STEEL, MUSTARD))]
            for side in (-1, 1):
                path = []
                for rp in rs:
                    path += rp.line(side)
                w.routes[team].append(path + [f(x * 2.1, -760, -84)])
            for y, z in ((-10890, 3330), (-8340, 2840), (-5780, 1780), (-3660, 860)):
                w.rings.append((f(x, y, z), f(0, 1, 0), 330, MUSTARD))

        # shortcut 1: mortar pad on an outrigger, over the first ramp
        w.box(660, -13420, Z - 60, 860, -13220, Z, STEEL, PAINT, r=r)
        w.tubes.append((f(560, -13320, Z - 60), f(760, -13320, Z - 40), 14, 14, STEEL))
        a, b = f(760, -13320, Z + 36), f(484, -10932, 3330)
        w.pads.append((a[0], a[1], Z, 70, shot(a, b, 1.6)))
        # shortcut 2: slip hoop outside the lane, thrown straight up onto the ring
        w.gates.append((f(1050, -3500, 900), f(0, 1, 0), 270, f(*HOOP_TO), HOOP_T, 'Slip hoop'))

        # islets outside the ring
        x, y, _ = f(4100, 0, 0)
        w.disc(x, y, 140, 380, 50, TIMBER, WOOD)
        w.rock(x, y, 90, 372, 520)
        w.balloon(x, y, 1080, 330, CREAM, c, 140, 330)
        w.disc(x, y + 170, 220, 70, 80, MUSTARD, PAINT, 8)
        w.pickups.append(['awp', (x, y - 130, 170), 0.0])
        w.pickups.append(['armour', (x, y + 280, 170), 0.0])
        s = -1 if r else 1
        a, b = (s * 1230, 0, -84), (s * 3930, 0, 176)
        w.pads.append((a[0], a[1], -120, 70, launch(a, b, 860)))
        # shortcut 3: islet pad straight into the tower's gallery
        a, b = (s * 3860, 0, 176), (s * 150, 0, 1500)               # passes under the ring
        w.pads.append((a[0], a[1], 140, 60, launch(a, b, 1525)))

    # the Roost: central island with the Windspire
    w.disc(0, 0, -120, 1450, 60, TIMBER, WOOD, 20)
    w.disc(0, 0, -128, 1466, 40, STEEL, PAINT, 20, solid=False)
    w.rock(0, 0, -180, 1420, 900)
    targets = []
    for k in (0, 1):
        path, head = carousel(0, 0, 61 + 180 * k, 3420, BIG, 1100, G1, (250, G2), [(1700, 58, -.36)])
        rp = w.ramp(path, (CREAM, STEEL)[k])
        ln = rp.line(-1, .5)                               # the banked inner face
        targets.append((('North ring', 'South ring')[k], (ln[1][0], ln[1][1], ln[1][2] + 60), .85))
        a = radians(head)
        ex, ey = path[-1][0] + cos(a) * 1500, path[-1][1] + sin(a) * 1500
        m = 820 / (hypot(ex, ey) or 1)
        w.loops.append((k, ln[1:] + [(ex * m, ey * m, -84)]))
        n = len(path)
        for j in (n // 3, int(n * .66)):
            p, q = path[j], path[j + 1]
            d = (q[0] - p[0], q[1] - p[1])
            ln = hypot(*d)
            g = ((p[0], p[1], p[2] - 190), (d[0] / ln, d[1] / ln, 0), 420, TEAM_COLOR[k])
            w.rings.append(g)
        w.lap_gates.append(g)
    targets += [('East islet', (4100, -60, 176), 3.0), ('West islet', (-4100, 60, 176), 3.0)]
    w.tower(0, 0, -120, 3560, 1454, MUSTARD, targets)
    w.balloon(0, 0, 4900, 560, MUSTARD, PLUM, 3600, 262)
    for i in range(8):
        a = pi / 8 + i * pi / 4
        x, y, big = cos(a) * 640, sin(a) * 640, i % 2
        k = 62 if big else 44
        w.box(x - k, y - k, -120, x + k, y + k, -120 + (112 if big else 58), (TIMBER, STEEL)[big], (WOOD, PAINT)[big])
        if big:
            w.box(x - k - 70, y - 30, -120, x - k - 8, y + 30, -78, TIMBER, WOOD)
        w.nodes.append((cos(a - pi / 8) * 930, sin(a - pi / 8) * 930))
    for i, kind in enumerate(('health', 'ammo', 'm3', 'health', 'ammo', 'ak47')):
        a = i * pi / 3 + .26
        w.pickups.append([kind, (cos(a) * 1080, sin(a) * 1080, -90), 0.0])
    w.pickups.append(['mp5', (0, 320, 1484), 0.0])
    w.grid = [(cos(i * pi / 6 + .26) * 930, sin(i * pi / 6 + .26) * 930, -83, degrees(i * pi / 6 + .26) + 180) for i in range(12)]
    pylons(w)
    scenery(w, 7, 5200, 13000)
    return w.done()



# --- Chalk Sound: white slopes over open water
def flow(legs, stretch, tilt, start):
    """Ramp paths for legs of (length, grade at the start, grade at the end, turn, gap after), walked from
    `start` toward +y. Returns the paths and where a rider coming off the last one touches down."""
    x, y, z = start
    head, top, out = 90.0, z + 60, []
    for length, g0, g1, turn, gap in legs:
        n = max(4, round(abs(turn) / 7), round(abs(g1 - g0) / .045))
        path, step = [(x, y, z)], length * stretch / n
        for i in range(n):
            a = radians(head + turn / n / 2)
            g = (g0 + (g1 - g0) * (i + .5) / n) * tilt
            x, y, z = x + cos(a) * step, y + sin(a) * step, z + g * step
            path.append((x, y, z))
            head += turn / n
        out.append(path)
        g = g1 * tilt
        hv = min(1900.0, sqrt(2 * GRAVITY * max(200.0, top - z))) / sqrt(1 + g * g)
        t = (gap or 1250) / hv
        x, y = x + cos(radians(head)) * hv * t, y + sin(radians(head)) * hv * t
        z += hv * g * t - GRAVITY * t * t / 2 - 120 if gap else -690
    return out, (x, y, z)


def reach(legs, start, dist, drop):
    """Stretch and tilt the legs until they touch down `dist` away and `drop` lower."""
    k, g = 1.0, 1.0
    for _ in range(60):
        paths, end = flow(legs, k, g, start)
        k *= (dist / hypot(end[0], end[1])) ** .7
        g *= (drop / -end[2]) ** .7
    return paths, end


SEA = -1150.0


def chalk_sound():
    w = World('Chalk Sound')
    w.sea, w.kill_z = SEA, SEA + 10
    CHALK, PALE, DARK, YEL = (.86, .84, .77), (.60, .575, .52), (.27, .27, .26), (.93, .74, .22)
    Z, D = 4300, 11000

    def slope(path, wd=RW, h=RH):
        rp = Ramp(path, CHALK, wd, h)
        for b in rp.brushes:
            b.mat = SLOPE
        w.ramps.append(rp)
        w.brushes += rp.brushes
        for a, b in zip(path, path[1:]):
            w.tubes.append((a, b, 6, 6, DARK, PAINT, 4))
        return rp
    # two ways down: the long scoop on the left, the switchback on the right
    ways = [((-820, -800), [(4300, -.436, -.129, -13, 409), (2500, -.228, -.135, -20, 324), (1800, -.161, -.10, 0, 0)]),
            ((820, -800), [(1900, -.463, -.293, 0, 411), (3400, -.236, -.167, 42, 428), (3200, -.198, -.11, -15, 399), (1800, -.128, -.077, 10, 0)])]
    for team in (0, 1):
        r, c = bool(team), TEAM_COLOR[team]
        f = lambda *p: _half(p, r)
        cx, cy, _ = f(0, -D, 0)
        # the spawn tower
        w.disc(cx, cy, Z, 600, 70, PALE, SLAB, 8)
        w.disc(cx, cy, Z - 70, 585, 50, DARK, PAINT, 8, solid=False)
        w.box(-230, -D - 200, SEA, 230, -D + 60, Z - 100, PALE, SLAB, r=r)
        w.box(-330, -D - 290, Z - 420, 330, -D + 150, Z - 118, DARK, PAINT, r=r)
        for x, k in ((-150, YEL), (-105, c), (105, c), (150, YEL)):                      # painted bands down the shaft
            w.box(x - 20, -D + 60, SEA, x + 20, -D + 66, Z - 430, k, PAINT, False, r)
        w.box(-430, -D - 470, Z, 430, -D - 440, Z + 290, PALE, SLAB, r=r)
        for sx in (-1, 1):
            a, b = sorted((sx * 430, sx * 400))
            w.box(a, -D - 440, Z, b, -D - 150, Z + 290, PALE, SLAB, r=r)
        w.box(-470, -D - 500, Z + 290, 470, -D - 110, Z + 325, DARK, PAINT, r=r)
        w.box(-430, -D - 146, Z + 236, 430, -D - 140, Z + 290, c, PAINT, False, r)
        for x, y, z in ((-300, -340, 0), (-300, -340, 80), (300, -340, 0)):
            w.box(x - 60, -D + y - 40, Z + z, x + 60, -D + y + 40, Z + z + 76, CREAM, PAINT, r=r)
        for i in range(8):
            w.spawns[team].append((*f(-165 + (i % 4) * 110, -D - 60 + (i // 4) * 130, Z + 37), 270 if r else 90))
        for (tx, ty), legs in ways:
            dx, dy = tx, ty + D
            paths, end = reach(legs, (0, 640, -60), hypot(dx, dy), Z + 120)
            a = atan2(dy, dx) - atan2(end[1], end[0])
            lines = {1: [], -1: []}
            for p in paths:
                rp = slope([f(*spin(q, a, (0, -D))[:2], q[2] + Z) for q in p])
                for s in (1, -1):
                    lines[s] += rp.line(s)
            for s in (1, -1):
                w.routes[team].append(lines[s] + [f(tx, ty, -84)])
        # gun platforms out on the water, one pad each way
        x, y, _ = f(3300, -1500, 0)
        w.box(3000, -1750, -10, 3600, -1250, 60, PALE, SLAB, r=r)
        w.box(3220, -1580, SEA, 3380, -1420, -10, PALE, SLAB, r=r)
        w.box(3420, -1740, 60, 3590, -1600, 150, DARK, SLAB, r=r)
        w.pickups.append(['awp', (*f(3300, -1650, 0)[:2], 90), 0.0])
        w.pickups.append(['armour', (*f(3500, -1340, 0)[:2], 90), 0.0])
        a, b = f(1180, -640, -84), f(3240, -1500, 96)
        w.pads.append((a[0], a[1], -120, 70, launch(a, b, 860)))
        a, b = f(3080, -1400, 96), f(150, 0, 1500)
        w.pads.append((a[0], a[1], 60, 60, launch(a, b, 1525)))

    # the quay in the middle, the wind tower and its two curls
    w.disc(0, 0, -120, 1480, 70, PALE, SLAB, 16)
    w.disc(0, 0, -190, 1440, 60, DARK, PAINT, 16, solid=False)
    for i in range(4):
        a = pi / 4 + i * pi / 2
        x, y = cos(a) * 980, sin(a) * 980
        w.box(x - 130, y - 130, SEA, x + 130, y + 130, -190, PALE, SLAB)
        x, y = cos(a) * 700, sin(a) * 700
        w.box(x - 85, y - 85, -120, x + 85, y + 85, -10, DARK, SLAB)
        w.box(x - 92, y - 92, -10, x + 92, y + 92, 2, YEL, PAINT)
    for i in range(8):
        a = i * pi / 4
        w.nodes.append((cos(a) * 950, sin(a) * 950))
        if i % 2 == 0:
            w.panel(0, 0, a, 1385, 26, 190, -120, -66, DARK, SLAB)
    targets, T1 = [], 2300
    for k in (0, 1):
        far, rad = 2700, 1150
        half = degrees(atan2(rad, far))
        path = [(560, 0, T1 - 130)]
        whole = far - 560 + rad * radians(180 + 2 * half) + far - 2050
        g = lambda u: -(.30 - .20 * u)                                 # steep at first, flat at the end
        def go(length, turn, n):
            nonlocal head, run
            for _ in range(n):
                a = radians(head + turn / n / 2)
                x, y, z = path[-1]
                s = length / n
                path.append((x + cos(a) * s, y + sin(a) * s, z + g((run + s / 2) / whole) * s))
                run, head = run + s, head + turn / n
        head, run = 0.0, 0.0
        go(far - 560, 0, 3)
        go(rad * radians(180 + 2 * half), 180 + 2 * half, 30)
        go(far - 2050, 0, 2)
        rp = slope([spin(q, pi * k + CURL) for q in path])
        ln = rp.line(-1, .5)
        targets.append((('East curl', 'West curl')[k], (*ln[1][:2], ln[1][2] + 60), .85))
        e = rp.path[-1]
        m = 800 / hypot(e[0], e[1])
        w.loops.append((k, ln[1:] + [(e[0] * m, e[1] * m, -84)]))
    n0 = len(w.brushes)
    w.tower(0, 0, -120, T1, 1454, YEL, targets)
    w.tubes = [(*q[:4], PALE, SLAB, *q[6:]) if q[5:6] == (STONE,) else q for q in w.tubes]
    for b in w.brushes[n0:]:
        if b.mat == STONE or b.mat == WOOD:
            b.mat, b.color = SLAB, PALE
    for i in range(12):                                                # the cage round the cannon
        a, b = i * pi / 6, (i + 1) * pi / 6
        P = lambda q, z: (cos(q) * 330, sin(q) * 330, T1 + z)
        w.tubes.append((P(a, 0), P(a, 460), 6, 6, DARK, PAINT, 4))
        for z in (30, 170, 310, 460):
            w.tubes.append((P(a, z), P(b, z), 5, 5, DARK, PAINT, 4))
        w.tubes.append((P(a, 460), (0, 0, T1 + 460), 5, 5, DARK, PAINT, 4))
    for i, kind in enumerate(('health', 'ammo', 'm3', 'health', 'ammo', 'ak47')):
        a = i * pi / 3 + .26
        w.pickups.append([kind, (cos(a) * 1180, sin(a) * 1180, -90), 0.0])
    w.pickups.append(['mp5', (0, 320, 1484), 0.0])
    return w.done()


CURL = radians(-8)


HOOP_TO, HOOP_T = (2804, -606, 2465), 2.0
BIG, G1, G2 = 3000, -.16, -.07
B0, B1, BA = 3360, 300, 120
C0, C1, D0, D1, E0 = 2900, 2140, 1860, 1260, 910
G3 = (-.08, -.06, -.02, -.08, -.04, -.04)
NEEDLE, NSIDE, NOFF, NRAD = 450, -1, 380, 1450


def pylons(w):
    """Steel trestles carrying the ramps down into the cloud, wherever nothing is in the way."""
    foot = w.kill_z - 700
    for rp in w.ramps:
        run = 700.0
        for i in range(1, len(rp.path)):
            p, q = rp.path[i - 1], rp.path[i]
            seg = hypot(q[0] - p[0], q[1] - p[1])
            while run < seg:
                k = run / seg
                x, y, z = (p[j] + (q[j] - p[j]) * k for j in range(3))
                run += 1300
                if any(o is not rp and any((c[0] - x) ** 2 + (c[1] - y) ** 2 < 620 ** 2 and c[2] < z for a, b in zip(o.path, o.path[1:])
                       for c in [[a[j] + (b[j] - a[j]) * t / 4 for j in range(3)] for t in range(5)]) for o in w.ramps):
                    continue
                if any((t['x'] - x) ** 2 + (t['y'] - y) ** 2 < 1750 ** 2 for t in w.towers) or \
                        any(o is rp and abs(j - i) > 4 and (c[0] - x) ** 2 + (c[1] - y) ** 2 < 700 ** 2 and c[2] < z
                            for o in (rp,) for j, c in enumerate(rp.path)):
                    continue
                rx, ry = rp.perp[i]
                top = z - rp.h
                P = lambda s, zz: (x + rx * s * (rp.w * .72 + (top - zz) * .055), y + ry * s * (rp.w * .72 + (top - zz) * .055), zz)
                for s in (-1, 1):
                    w.tubes.append((P(s, top + 4), P(s, foot), 15, 22, STEEL))
                zz = top - 10
                while zz > foot + 500:
                    nz = max(foot, zz - 620)
                    w.tubes.append((P(-1, zz), P(1, nz), 6, 6, STEEL, 2, 4))
                    w.tubes.append((P(1, zz), P(-1, nz), 6, 6, STEEL, 2, 4))
                    w.tubes.append((P(-1, nz), P(1, nz), 8, 8, STEEL, 2, 4))
                    zz = nz
            run -= seg


def scenery(w, seed, near, far):
    """Distant drifting islets, balloons and kites. Never solid."""
    import random
    rnd = random.Random(seed)
    ox, oy = (w.towers[-1]['x'] / 2, w.towers[-1]['y'] / 2)
    for i in range(26):
        a, d = i * 2.4, rnd.uniform(near, far)
        x, y, z = ox + cos(a) * d, oy + sin(a) * d * 1.3, w.kill_z + rnd.uniform(1000, 4200)
        if any((x - p[0]) ** 2 + (y - p[1]) ** 2 < 1900 ** 2 for rp in w.ramps for p in rp.path) or \
           any((x - s[0]) ** 2 + (y - s[1]) ** 2 < 2200 ** 2 for t in w.spawns for s in t):
            continue
        c = rnd.choice((CORAL, TEAL, MUSTARD, PLUM))
        if i % 3 == 0:
            k = rnd.uniform(260, 620)
            w.disc(x, y, z, k, 40, TIMBER, WOOD, 10, solid=False)
            w.rock(x, y, z - 38, k * .98, k * 1.5, solid=False)
            w.balloon(x, y, z + 900, 300, c, CREAM, z, 150)
        else:
            w.kites.append((x, y, z + 500, rnd.uniform(90, 170), rnd.uniform(0, 6.28), c))


def lay(w, legs, x, y, z, head, top, lines, cols, k0=0):
    """Chain ramps from (length, grade, turn, gap after, side shift) and extend the riding lines."""
    for i, (length, grade, turn, gap, shift) in enumerate(legs):
        path = [(x, y, z)]
        if turn:
            head = arc(path, head, length / radians(abs(turn)), turn, grade)
        else:
            straight(path, head, length, grade, 4)
        x, y, z = path[-1]
        rp = w.ramp(path, cols[(i + k0) % len(cols)])
        for s in (1, -1):
            lines[s] += rp.line(s)
        a = radians(head)
        v = min(1900.0, sqrt(2 * GRAVITY * max(200.0, top - z)))
        hv = v / sqrt(1 + grade * grade)
        if gap:
            t = gap / hv
            w.rings.append(((x + cos(a) * gap * .5 + sin(a) * shift * .5, y + sin(a) * gap * .5 - cos(a) * shift * .5,
                             z - 220 + hv * grade * t * .5), (cos(a), sin(a), 0), 420, cols[(i + k0 + 1) % len(cols)]))
            x += cos(a) * gap + sin(a) * shift
            y += sin(a) * gap - cos(a) * shift
            z += hv * grade * t - GRAVITY * t * t / 2 - 120
    return x, y, z, head


def long_drop():
    w = World('The Long Drop')
    w.box(-420, -900, 5920, 420, 0, 6000, TIMBER)
    w.box(-435, -915, 5880, 435, 15, 5920, STEEL, PAINT)
    w.rocks.append((0, -450, 5882, 430, 480))
    w.box(-420, -930, 5860, 420, -900, 6150, PLUM, PAINT)
    w.balloon(0, -450, 7050, 470, PLUM, MUSTARD, 6000, 420)
    for i in range(8):
        w.spawns[0].append((-90 + 60 * (i % 4), -700 + 120 * (i // 4), 6037, 90))
    cols = (PLUM, MUSTARD, CORAL, TEAL, CREAM)
    legs = [(2200, -.38, 0, 380, 0), (2000, -.18, 40, 420, 0), (1700, -.12, -30, 420, 60),
            (2400, -.18, -55, 440, 0), (1500, -.06, 0, 520, -60), (2400, -.15, 35, 460, 0),
            (1700, -.10, 28, 460, 50), (2800, -.12, -55, 480, 0), (1700, -.16, 0, 460, -50),
            (1500, -.08, 0, 0, 0)]
    one = {1: [], -1: []}
    x, y, z, head = lay(w, legs, 0.0, 70.0, 5940.0, 90.0, 6000.0, one, cols)
    # halfway: land, enter the tower, ride the wind up and get fired into part two
    a = radians(head)
    tx, ty, tz = x + cos(a) * 1500, y + sin(a) * 1500, z - 620
    w.disc(tx, ty, tz, 1100, 60, TIMBER, WOOD, 20)
    w.disc(tx, ty, tz - 8, 1114, 40, STEEL, PAINT, 20, solid=False)
    w.rock(tx, ty, tz - 60, 1080, 800)
    ztop = tz + 3100
    ring, h2 = carousel(tx, ty, head, ztop - 140, 2700, 1050, -.15, (300, -.07), [])
    rp = w.ramp(ring, CREAM)
    two = {s: rp.line(s, .5)[1:] for s in (1, -1)}
    targets = [('The Corkscrew', (*two[-1][0][:2], two[-1][0][2] + 60), .85)]
    n = len(ring)
    for j in (4, n // 2):
        p, q = ring[j], ring[j + 1]
        ln = hypot(q[0] - p[0], q[1] - p[1])
        w.rings.append(((p[0], p[1], p[2] - 190), ((q[0] - p[0]) / ln, (q[1] - p[1]) / ln, 0), 420, TEAL))
    ex, ey, ez = ring[-1]
    b = radians(h2)
    ex, ey, ez = ex + cos(b) * 460, ey + sin(b) * 460, ez - 220
    w.rings.append(((ex - cos(b) * 230, ey - sin(b) * 230, ez - 80), (cos(b), sin(b), 0), 420, CORAL))
    # shortcut: the Needle, a thin steep ramp that skips the corkscrew
    def back(hs):
        path = [(0.0, 0.0, 0.0)]
        arc(path, hs, NRAD, h2 - hs, 0)
        px, py = path[-1][0], path[-1][1]
        qx, qy = ex + sin(b) * NOFF - px - tx, ey - cos(b) * NOFF - py - ty
        return qx, qy, qx * sin(radians(hs)) - qy * cos(radians(hs))
    lo, hi = h2 - 175, h2 - 60
    for _ in range(40):
        mid = (lo + hi) / 2
        if (back(mid)[2] > 0) == (back(lo)[2] > 0):
            lo = mid
        else:
            hi = mid
    qx, qy, _ = back(lo)
    d = hypot(qx, qy)
    length = d - 520 + NRAD * radians(h2 - lo)
    z0, z1 = ztop - 200, ez + NEEDLE
    path = [(tx + cos(radians(lo)) * 520, ty + sin(radians(lo)) * 520, z0)]
    g = (z1 - z0) / length
    straight(path, lo, 420, g)
    straight(path, lo, d - 940, g, 2)
    arc(path, lo, NRAD, h2 - lo, g)
    needle = w.ramp(path, CORAL, 150, 270)
    ln = needle.line(NSIDE, .5)
    targets.append(('The Needle: narrow, steep, skips the corkscrew', (*ln[1][:2], ln[1][2] + 60), .85))
    legs = [(2000, G3[0], 0, 460, 0), (2600, G3[1], -45, 460, 0), (1800, G3[2], 0, 480, 30), (2600, G3[3], 40, 460, 0),
            (2200, G3[4], -30, 460, 0), (1700, G3[5], 0, 0, 0)]
    nx, ny, nz, h3 = lay(w, legs, ex, ey, ez, h2, ez + 1500, two, cols, 1)
    a = radians(h3)
    fx, fy, fz = nx + cos(a) * 1500, ny + sin(a) * 1500, nz - 620
    w.disc(fx, fy, fz, 1100, 60, TIMBER, WOOD, 20)
    w.disc(fx, fy, fz - 8, 1114, 40, STEEL, PAINT, 20, solid=False)
    w.rock(fx, fy, fz - 60, 1080, 800)
    w.balloon(fx, fy, fz + 1700, 480, MUSTARD, CORAL, fz, 940)
    w.tower(tx, ty, tz, ztop, tz + 1200, TEAL, targets)
    w.balloon(tx, ty, ztop + 1300, 520, TEAL, CREAM, ztop + 40, 262)
    w.finish = (fx, fy, fz, 1100)
    w.kill_z = min(tz, fz) - 1100.0
    end = (fx, fy, fz + 36)
    joint = len(rp.path) - 1
    for s, k in ((1, 0), (-1, 0), (1, 1)):
        mid = (tx - cos(radians(head)) * 700, ty - sin(radians(head)) * 700, tz + 36)
        second = two[-1] if k == 0 else ln[1:] + two[1][joint + 2:]
        w.tours.append([('ride', one[s] + [mid]), ('tower', k), ('ride', second + [end])])
        w.routes[0].append(one[s] + [mid])
    pylons(w)
    scenery(w, 3, 5000, 14000)
    return w.done()

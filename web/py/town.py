"""Saffron Wells: an original desert town for team fights. A stepped well sits in the middle, a covered
market runs along the north, a caravan yard along the south, and an aqueduct crosses above it all.
Collision is plain blocks; everything you see is written straight into one vertex list."""
import random
from array import array
from math import sin, cos, pi, sqrt, hypot, floor
from physics import Block
from world import World

GROUND, PLASTER, BRICK, PAVING, ASHLAR, PLANK, CLIFF, SAND, TILE, RUG, LEAF, SWAY, WATER = range(20, 33)
METAL, LEATHER, LAMP = 2, 12, 4

LIME, OCHRE, ROSE, BONE = (.93, .87, .76), (.86, .70, .50), (.84, .65, .52), (.90, .81, .66)
STONE, SANDC, WOODC, DARK = (.80, .70, .56), (.87, .72, .52), (.52, .38, .26), (.035, .035, .04)
INDIGO, MOSS, RUST, SAFFRON = (.17, .24, .44), (.30, .40, .32), (.58, .27, .17), (.88, .60, .18)
IRON, CLAY = (.20, .20, .21), (.70, .42, .28)
GREY = (.62, .56, .48)


def _h(ix, iy):
    n = (ix * 374761393 + iy * 668265263) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    return ((n ^ (n >> 16)) & 0xffff) / 65535.0


def noise(x, y):
    i, j = floor(x), floor(y)
    f, g = x - i, y - j
    f, g = f * f * (3 - 2 * f), g * g * (3 - 2 * g)
    a, b, c, d = _h(i, j), _h(i + 1, j), _h(i, j + 1), _h(i + 1, j + 1)
    return (a + (b - a) * f) * (1 - g) + (c + (d - c) * f) * g


def fbm(x, y, n=4):
    s, a = 0.0, .5
    for _ in range(n):
        s += a * noise(x, y)
        x, y, a = x * 2.03 + 17.1, y * 2.03 + 5.3, a * .5
    return s


def mix(a, b, k):
    return tuple(p + (q - p) * k for p, q in zip(a, b))


class Town(World):
    def __init__(self, name):
        super().__init__(name)
        self.verts = array('f')
        self.rnd = random.Random(11)
        self.lamps = []                 # point lights: (x, y, z, radius, colour)
        self.plan = []                  # building outlines for the radar
        self.desert = True
        self.shop_z = -900.0
        self.kill_z = -1500.0

    # --- raw geometry
    def tri(self, a, b, c, na, nb, nc, col, mat, u=(0, 0), v=(0, 0), w=(0, 0)):
        self.verts.extend((*a, *na, *col, *u, mat, *b, *nb, *col, *v, mat, *c, *nc, *col, *w, mat))

    def quad(self, a, b, c, d, n, col, mat, ns=None, uv=None):
        na, nb, nc, nd = ns or (n, n, n, n)
        ua, ub, uc, ud = uv or ((0, 0),) * 4
        self.tri(a, b, c, na, nb, nc, col, mat, ua, ub, uc)
        self.tri(a, c, d, na, nc, nd, col, mat, ua, uc, ud)

    def solid(self, *b):
        self.brushes.append(Block(*b))

    def cube(self, x0, y0, z0, x1, y1, z1, col, mat, bevel=0.0, solid=False, yaw=0.0, tilt=0.0, skip=''):
        """Box with rounded-looking edges. `yaw` turns it about its centre, `tilt` pitches it."""
        if solid:
            self.solid(x0, y0, z0, x1, y1, z1)
        o = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
        h = ((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2)
        cy, sy, ct, st = cos(yaw), sin(yaw), cos(tilt), sin(tilt)
        X, Y, Z = (cy * ct, sy * ct, st), (-sy, cy, 0.0), (-cy * st, -sy * st, ct)
        P = lambda a, b, c: tuple(o[i] + X[i] * a + Y[i] * b + Z[i] * c for i in range(3))
        V = (X, Y, Z)
        N = lambda ax, s: tuple(c * s for c in V[ax])
        b = min(bevel, min(h) * .45)
        for ax in range(3):
            i, j = (ax + 1) % 3, (ax + 2) % 3
            for s in (1, -1):
                if ax == 2 and ('t' if s > 0 else 'b') in skip:
                    continue
                q = []
                for p, r in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    c = [0, 0, 0]
                    c[ax], c[i], c[j] = s * h[ax], p * (h[i] - b), r * (h[j] - b)
                    q.append(P(*c))
                self.quad(*(q if s > 0 else q[::-1]), N(ax, s), col, mat)
        if not b:
            return
        for ax in range(3):                                  # the edges parallel to axis ax
            i, j = (ax + 1) % 3, (ax + 2) % 3
            for p in (1, -1):
                for r in (1, -1):
                    q = []
                    for e, k in ((-1, 0), (1, 0), (1, 1), (-1, 1)):
                        c = [0, 0, 0]
                        c[ax] = e * (h[ax] - b)
                        c[i] = p * (h[i] - (b if k else 0))
                        c[j] = r * (h[j] - (0 if k else b))
                        q.append(P(*c))
                    ni, nj = N(i, p), N(j, r)
                    self.quad(*q, ni, col, mat, (ni, ni, nj, nj))

    def lathe(self, x, y, z, prof, col, mat, sides=16, lean=(0, 0), wob=0.0, top=None):
        """Surface of revolution from (radius, height) pairs, bottom to top."""
        rings = []
        for j, (r, h) in enumerate(prof):
            a, b = prof[max(0, j - 1)], prof[min(len(prof) - 1, j + 1)]
            dr, dh = b[0] - a[0], b[1] - a[1]
            ln = hypot(dr, dh) or 1
            row = []
            for i in range(sides + 1):
                t = 2 * pi * i / sides
                c, s = cos(t), sin(t)
                k = r * (1 + wob * (noise(i % sides * .9 + x, j * .8 + y) - .5))
                row.append(((x + c * k + lean[0] * h, y + s * k + lean[1] * h, z + h), (c * dh / ln, s * dh / ln, -dr / ln)))
            rings.append(row)
        for a, b in zip(rings, rings[1:]):
            for i in range(sides):
                p, q, r, s = a[i], a[i + 1], b[i + 1], b[i]
                self.quad(p[0], q[0], r[0], s[0], None, col, mat, (p[1], q[1], r[1], s[1]))
        if top:
            c = (x + lean[0] * prof[-1][1], y + lean[1] * prof[-1][1], z + prof[-1][1])
            for i in range(sides):
                self.tri(c, rings[-1][i][0], rings[-1][i + 1][0], (0, 0, 1), (0, 0, 1), (0, 0, 1), top, mat)

    def rod(self, a, b, r0, r1, col, mat, sides=7):
        d = [b[i] - a[i] for i in range(3)]
        ln = sqrt(sum(c * c for c in d)) or 1
        d = [c / ln for c in d]
        s = (d[1], -d[0], 0) if abs(d[2]) < .95 else (1, 0, 0)
        k = hypot(*s[:2]) or 1
        s = (s[0] / k, s[1] / k, 0)
        t = (d[1] * s[2] - d[2] * s[1], d[2] * s[0] - d[0] * s[2], d[0] * s[1] - d[1] * s[0])
        R = [tuple(s[i] * cos(k * 2 * pi / sides) + t[i] * sin(k * 2 * pi / sides) for i in range(3)) for k in range(sides + 1)]
        for p, q in zip(R, R[1:]):
            self.quad(*(tuple(e[i] + n[i] * r for i in range(3)) for e, n, r in ((a, p, r0), (a, q, r0), (b, q, r1), (b, p, r1))),
                      None, col, mat, (p, q, q, p))

    def cloth(self, a, b, c, d, cols, nu=14, nv=7, sag=16, sway=1.0, mat=SWAY, strip=1):
        """Hanging sheet between four corners. The free middle moves in the wind."""
        def P(u, v):
            k = 16 * u * (1 - u) * v * (1 - v)
            return tuple((a[i] * (1 - u) + b[i] * u) * (1 - v) + (d[i] * (1 - u) + c[i] * u) * v
                         - (sag * k * (.8 + .4 * noise(u * 5 + a[0], v * 4)) if i == 2 else 0) for i in range(3)), k
        def N(u, v):
            e = .02
            p, q, r = P(u, v)[0], P(u + e, v)[0], P(u, v + e)[0]
            s, t = [q[i] - p[i] for i in range(3)], [r[i] - p[i] for i in range(3)]
            n = (s[1] * t[2] - s[2] * t[1], s[2] * t[0] - s[0] * t[2], s[0] * t[1] - s[1] * t[0])
            ln = sqrt(sum(k * k for k in n)) or 1
            return tuple(k / ln for k in n)
        G = [[(P(i / nu, j / nv), N(i / nu, j / nv)) for i in range(nu + 1)] for j in range(nv + 1)]
        for j in range(nv):
            for i in range(nu):
                q = (G[j][i], G[j][i + 1], G[j + 1][i + 1], G[j + 1][i])
                self.quad(*(k[0][0] for k in q), None, cols[(i // strip) % len(cols)], mat,
                          [k[1] for k in q], [(k[0][1] * sway, i / nu) for k in q])

    # --- buildings
    def wall(self, x0, y0, x1, y1, z0, z1, col, mat=PLASTER, gaps=(), arch=True):
        """Straight wall with openings (from, to, low, high) measured along its long axis."""
        lx = x1 - x0 > y1 - y0
        lo, hi = (x0, x1) if lx else (y0, y1)
        B = lambda a, b, c, d: b > a and d > c and self.cube(*((a, y0, c, b, y1, d) if lx else (x0, a, c, x1, b, d)), col, mat, 2.5, True)
        at = lo
        for a, b, c, d in sorted(gaps):
            B(at, a, z0, z1)
            B(a, b, z0, c)
            B(a, b, d, z1)
            if c <= z0 + 1:
                (self.arch(a, b, d, (y0, y1), col, mat, True) if lx else self.arch(a, b, d, (x0, x1), col, mat, False)) if arch else 0
                for e in (a, b):                             # stone jambs
                    f = (e - 5, y0 - 3, z0, e + 5, y1 + 3, d + 2) if lx else (x0 - 3, e - 5, z0, x1 + 3, e + 5, d + 2)
                    self.cube(*f, STONE, ASHLAR, 1.5)
            at = b
        B(at, hi, z0, z1)

    def arch(self, a, b, top, across, col, mat, lx):
        """Fills the top corners of an opening so that it reads as a round arch."""
        m, r = (a + b) / 2, (b - a) / 2
        rise = min(r * .75, 52)
        P = lambda u, w, z: (u, w, z) if lx else (w, u, z)
        K = 12
        pts = [(m - r * cos(pi * i / K), top - rise + rise * sin(pi * i / K)) for i in range(K + 1)]
        for (u0, z0), (u1, z1) in zip(pts, pts[1:]):
            for w, s in ((across[0], -1), (across[1], 1)):
                n = (0, s, 0) if lx else (s, 0, 0)
                self.quad(P(u0, w, z0), P(u1, w, z1), P(u1, w, top + 1), P(u0, w, top + 1), n, col, mat)
                n0 = P(0, s, 0)
                # raised stone band following the curve
                f = lambda u, z, k: (m + (u - m) * k, top - rise + (z - top + rise) * k)
                (p0, q0), (p1, q1) = f(u0, z0, 1.16), f(u1, z1, 1.16)
                e = w + s * 3
                self.quad(P(u0, e, z0), P(u1, e, z1), P(p1, e, q1), P(p0, e, q0), n0, STONE, ASHLAR)
                self.quad(P(p0, e, q0), P(p1, e, q1), P(p1, w, q1), P(p0, w, q0), P(0, 0, 1), STONE, ASHLAR)
            un = P((m - (u0 + u1) / 2) / r, 0, (top - rise - (z0 + z1) / 2) / rise)
            ln = sqrt(sum(c * c for c in un)) or 1
            self.quad(P(u0, across[0] - 3, z0), P(u1, across[0] - 3, z1), P(u1, across[1] + 3, z1), P(u0, across[1] + 3, z0),
                      tuple(c / ln for c in un), STONE, ASHLAR)

    def _on(self, face, at, wall):
        """Local frame on a wall: (along, out, up) -> box corners."""
        def B(a0, o0, z0, a1, o1, z1, col, mat, bevel=0.0):
            if face == 'n':
                b = (at + a0, wall + o0, z0, at + a1, wall + o1, z1)
            elif face == 's':
                b = (at + a0, wall - o1, z0, at + a1, wall - o0, z1)
            elif face == 'e':
                b = (wall + o0, at + a0, z0, wall + o1, at + a1, z1)
            else:
                b = (wall - o1, at + a0, z0, wall - o0, at + a1, z1)
            self.cube(*b, col, mat, bevel)
        return B

    def window(self, face, at, wall, z, w=22, h=52, paint=INDIGO, lit=False):
        B, rnd = self._on(face, at, wall), self.rnd
        B(-w, .4, z, w, .9, z + h, (.95, .55, .2) if lit else DARK, LAMP if lit else 13)
        for s in (-1, 1):
            B(s * w - 4, 0, z - 4, s * w + 4, 7, z + h + 4, BONE, PLASTER, 1.2)
        B(-w - 8, 0, z + h, w + 8, 8, z + h + 9, WOODC, PLANK, 1.2)
        B(-w - 7, 0, z - 9, w + 7, 11, z - 2, STONE, ASHLAR, 1.5)
        n = 5
        for i in range(1, n):                                # wooden lattice
            a = -w + 2 * w * i / n
            B(a - 1, 1, z, a + 1, 3.2, z + h, WOODC, PLANK)
        for i in range(1, 6):
            q = z + h * i / 6
            B(-w, 1.6, q - 1, w, 3.8, q + 1, WOODC, PLANK)
        if rnd.random() < .65:
            for s in (-1, 1):                                # shutters folded back
                a, b = sorted((s * (w + 5), s * (w * 2 + 3)))
                B(a, .5, z - 1, b, 3.6, z + h + 1, paint, PLANK, .8)
                for q in (z + 8, z + h - 11):
                    B(a + 1.5, 3.4, q, b - 1.5, 4.8, q + 4, paint, PLANK)

    def door(self, face, at, wall, paint=INDIGO, w=25, h=94, z=0):
        B = self._on(face, at, wall)
        B(-w, .5, z, w, 2.5, z + h, paint, PLANK)
        for s in (-1, 1):
            B(s * (w + 4) - 5, 0, z, s * (w + 4) + 5, 8, z + h + 4, STONE, ASHLAR, 1.4)
        B(-w - 13, 0, z + h, w + 13, 9, z + h + 13, STONE, ASHLAR, 1.6)
        B(-w - 6, 0, z - 4, w + 6, 16, z + 5, STONE, ASHLAR, 1.5)
        for q in (z + 14, z + h * .5, z + h - 18):           # iron straps and studs
            B(-w + 2, 2.4, q, w - 2, 3.6, q + 4.5, IRON, METAL)
            for i in range(5):
                a = -w + 7 + i * (2 * w - 14) / 4
                B(a - 1.3, 3.4, q + 1, a + 1.3, 4.8, q + 3.6, IRON, METAL, .5)
        B(w - 11, 2.4, z + 44, w - 7, 6, z + 52, (.70, .52, .24), METAL, .6)

    def lantern(self, x, y, z, solid_light=True, radius=420, power=1.0):
        self.rod((x, y, z + 14), (x, y, z + 34), .5, .5, IRON, METAL, 4)
        self.lathe(x, y, z - 9, [(1, 0), (5, 1), (5.5, 3)], IRON, METAL, 8)
        self.lathe(x, y, z - 6, [(4.2, 0), (5.2, 6), (4.0, 13)], (1, .66, .30), LAMP, 8)
        self.lathe(x, y, z + 7, [(6.4, 0), (3.2, 5), (.6, 9)], IRON, METAL, 8)
        if solid_light:
            self.lamps.append((x, y, z, radius, (1.0 * power, .56 * power, .24 * power)))

    def house(self, x0, y0, x1, y1, h, col, faces='', doors=(), paint=INDIGO, solid=True, trim=True, dome=None):
        rnd = self.rnd
        if solid:
            self.solid(x0, y0, -10, x1, y1, h)
            self.plan.append((x0, y0, x1, y1))
        self.cube(x0, y0, -10, x1, y1, h, col, PLASTER, 4)
        if trim:                                              # parapet, plinth
            for b in ((x0 - 2, y0 - 2, x1 + 2, y0 + 12), (x0 - 2, y1 - 12, x1 + 2, y1 + 2), (x0 - 2, y0 + 12, x0 + 12, y1 - 12), (x1 - 12, y0 + 12, x1 + 2, y1 - 12)):
                self.cube(b[0], b[1], h - 6, b[2], b[3], h + 20, col, PLASTER, 4)
                self.cube(b[0] - 2, b[1] - 2, h + 20, b[2] + 2, b[3] + 2, h + 25, mix(col, STONE, .6), ASHLAR, 1.5)
        for face in faces:
            lo, hi, wall = (x0, x1, y1 if face == 'n' else y0) if face in 'ns' else (y0, y1, x1 if face == 'e' else x0)
            B = self._on(face, (lo + hi) / 2, wall)
            half = (hi - lo) / 2
            B(-half - 2, 0, -8, half + 2, 4, 20 + rnd.random() * 8, STONE, ASHLAR, 1.5)
            if h > 150:                                       # beam ends
                for i in range(int(half * 2 // 46)):
                    a = -half + 30 + i * 46
                    B(a - 3.6, 0, h - 34, a + 3.6, 13, h - 26, WOODC, PLANK, 1)
            n = max(1, int(half * 2 // 165))
            for i in range(n):
                a = (lo + hi) / 2 + (i - (n - 1) / 2) * half * 2 / n
                ds = [d for f, d in doors if f == face and abs(d - a) < 62]
                if ds:
                    self.door(face, ds[0], wall, paint)
                elif rnd.random() < .8:
                    self.window(face, a, wall, 50, paint=paint)
                if h > 230 and rnd.random() < .85:
                    self.window(face, a, wall, 160, 17, 44, paint, rnd.random() < .12)
            for f, d in doors:
                if f == face and all(abs(d - ((lo + hi) / 2 + (i - (n - 1) / 2) * half * 2 / n)) >= 62 for i in range(n)):
                    self.door(face, d, wall, paint)
            a = rnd.uniform(-.8, .8) * half
            B(a - 4, 0, h - 9, a + 4, 20, h - 3, CLAY, PLASTER, 1.2)     # rain spout
        if dome:
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            r = min(x1 - x0, y1 - y0) * .36
            self.lathe(cx, cy, h, [(r * 1.08, 0), (r * 1.08, 26), (r * 1.02, 30)], col, PLASTER, 24)
            self.lathe(cx, cy, h + 28, [(r * cos(i * pi / 24) * (1.02 if 0 < i < 4 else 1), r * 1.12 * sin(i * pi / 24)) for i in range(13)], dome, TILE, 32)
            self.rod((cx, cy, h + 26 + r * 1.1), (cx, cy, h + 60 + r * 1.1), 2, .5, (.78, .58, .27), METAL)

    def windcatcher(self, x, y, z, h, col):
        self.cube(x - 34, y - 34, z, x + 34, y + 34, z + h, col, PLASTER, 4)
        for i in range(4):
            face, wall, at = (('n', y + 34, x), ('s', y - 34, x), ('e', x + 34, y), ('w', x - 34, y))[i]
            B = self._on(face, at, wall)
            for k in range(-2, 3):
                B(k * 12 - 3.6, .3, z + h - 84, k * 12 + 3.6, 1, z + h - 20, DARK, LEATHER)
            B(-36, 0, z + h - 96, 36, 5, z + h - 89, STONE, ASHLAR, 1)
        self.cube(x - 39, y - 39, z + h, x + 39, y + 39, z + h + 9, STONE, ASHLAR, 2)

    def stairs(self, x0, x1, y0, y1, top, n, up=1, col=STONE):
        """Flight along x, climbing toward +x when up is 1."""
        for i in range(n):
            z = top * (i + 1) / n
            a, b = (x0 + (x1 - x0) * i / n, x1) if up > 0 else (x0, x1 - (x1 - x0) * i / n)
            self.solid(a, y0, 0, b, y1, z)
            c = (a, a + (x1 - x0) / n + 3) if up > 0 else (b - (x1 - x0) / n - 3, b)
            self.cube(c[0] - (2 if up > 0 else 0), y0, z - top / n - 2, c[1] + (2 if up < 0 else 0), y1, z, col, ASHLAR, 1.6)
            self.cube(c[0], y0 + 1, -4, c[1], y1 - 1, z - 2, OCHRE, PLASTER)

    # --- things standing about
    def crate(self, x, y, z, s, yaw=0.0, col=WOODC, solid=True):
        if solid:
            self.solid(x - s, y - s, z, x + s, y + s, z + 2 * s)
        self.cube(x - s + 1.5, y - s + 1.5, z + 1, x + s - 1.5, y + s - 1.5, z + 2 * s - 1, mix(col, DARK, .25), PLANK, 0, yaw=yaw)
        t = s * .17
        c, k = cos(yaw), sin(yaw)
        for ax in range(2):                                  # frame, corner posts
            for e in (-1, 1):
                for q in (z + t * .5, z + 2 * s - t * .5):
                    lx, ly = (0, e * (s - t * .5)) if ax else (e * (s - t * .5), 0)
                    px, py = x + lx * c - ly * k, y + lx * k + ly * c
                    hx, hy = (s, t * .5) if ax else (t * .5, s)
                    self.cube(px - hx, py - hy, q - t * .5, px + hx, py + hy, q + t * .5, col, PLANK, .8, yaw=yaw)
                lx, ly = e * (s - t * .5), (e if ax else -e) * (s - t * .5)
                px, py = x + lx * c - ly * k, y + lx * k + ly * c
                self.cube(px - t * .55, py - t * .55, z, px + t * .55, py + t * .55, z + 2 * s, col, PLANK, .8, yaw=yaw)

    def jar(self, x, y, z=0, k=1.0, col=CLAY):
        self.lathe(x, y, z, [(r * k, h * k) for r, h in ((.1, 0), (8, 0), (11, 5), (15, 15), (16, 23), (14, 31), (9, 37), (7, 40), (9, 43), (9.5, 44.5), (7.6, 44.5), (6, 40))], col, PLASTER, 20)
        for s in (-1, 1):
            p = [(x + s * 7 * k, y, z + 40 * k), (x + s * 15 * k, y, z + 39 * k), (x + s * 14.4 * k, y, z + 30 * k)]
            for a, b in zip(p, p[1:]):
                self.rod(a, b, 1.5 * k, 1.5 * k, col, PLASTER, 6)
        if k > .8:
            self.solid(x - 13 * k, y - 13 * k, z, x + 13 * k, y + 13 * k, z + 42 * k)

    def barrel(self, x, y, z=0):
        self.lathe(x, y, z, [(11, 0), (13, 8), (14.2, 18), (13, 30), (11.4, 38)], WOODC, PLANK, 18, top=mix(WOODC, DARK, .3))
        for r, h in ((12.6, 5), (14.2, 13), (14.2, 23), (12.7, 31)):
            self.lathe(x, y, z + h, [(r, 0), (r + .8, .2), (r + .8, 2.6), (r, 2.8)], IRON, METAL, 18)
        self.solid(x - 12, y - 12, z, x + 12, y + 12, z + 38)

    def sacks(self, x, y, z, n, yaw=0.0):
        c, s = cos(yaw), sin(yaw)
        for row in range(2):
            for i in range(n - row):
                a = (i - (n - row - 1) / 2) * 27
                px, py = x + a * c, y + a * s
                k = self.rnd.uniform(.92, 1.06)
                P = []
                for j in range(9):
                    q = pi * j / 8
                    P.append((sin(q) ** .55 * 13 * k + .1, 6.6 - cos(q) * 6.4))
                self.lathe(px, py, z + row * 12, P, mix((.70, .60, .44), OCHRE, self.rnd.random()), RUG, 12, wob=.14)
        self.solid(x - abs(c) * n * 13 - 11, y - abs(s) * n * 13 - 11, z, x + abs(c) * n * 13 + 11, y + abs(s) * n * 13 + 11, z + 24)

    def cart(self, x, y, side=1):
        self.cube(x - 46, y - 24, 26, x + 46, y + 24, 31, WOODC, PLANK, 1)
        for yy in (-24, 22):
            for q in (36, 45):
                self.cube(x - 46, y + yy, q, x + 46, y + yy + 2.5, q + 6, WOODC, PLANK, .6)
            for xx in (-44, 0, 42):
                self.cube(x + xx, y + yy - 1, 24, x + xx + 4, y + yy + 3.5, 54, WOODC, PLANK, .6)
            wy = y + yy * 1.25 + (3 if yy > 0 else -1)
            for i in range(16):                               # spoked wheels
                a, b = i * pi / 8, (i + 1) * pi / 8
                self.rod((x + cos(a) * 23, wy, 24 + sin(a) * 23), (x + cos(b) * 23, wy, 24 + sin(b) * 23), 2.3, 2.3, WOODC, PLANK, 6)
                if i % 2:
                    self.rod((x, wy, 24), (x + cos(a) * 23, wy, 24 + sin(a) * 23), 1.5, 1.2, WOODC, PLANK, 5)
            self.rod((x, wy - 4, 24), (x, wy + 4, 24), 4, 4, IRON, METAL, 10)
            self.rod((x + 46 * side, y + yy, 28), (x + 112 * side, y + yy * .7, 5), 2, 1.6, WOODC, PLANK, 6)
        for i in range(3):
            self.lathe(x - 26 + i * 24, y + self.rnd.uniform(-6, 6), 31, [(.1, 0), (12, 1), (13, 8), (10, 16), (3, 21), (4, 24)], (.72, .62, .46), RUG, 12, wob=.12)
        self.solid(x - 48, y - 30, 0, x + 48, y + 30, 48)

    def stall(self, x, y, side, cols):
        """Market stall: counter, goods, striped cloth roof. `side` is +1 when it faces +y."""
        w = 70
        d = lambda a, b: tuple(sorted((y + a * side, y + b * side)))
        y0, y1 = d(-20, 22)
        self.cube(x - w, y0, 0, x + w, y1, 34, WOODC, PLANK, 1.5, True)
        self.cube(x - w - 4, y0 - 4, 34, x + w + 4, y1 + 4, 38, mix(WOODC, BONE, .3), PLANK, 1.2)
        for sx in (-1, 1):
            self.rod((x + sx * w, y + 28 * side, 0), (x + sx * w, y + 28 * side, 92), 2.6, 2.2, WOODC, PLANK)
            self.rod((x + sx * w, y - 26 * side, 0), (x + sx * w, y - 26 * side, 122), 2.6, 2.2, WOODC, PLANK)
        c = [(x - w - 8, y + 40 * side, 90), (x + w + 8, y + 40 * side, 90), (x + w + 8, y - 28 * side, 122), (x - w - 8, y - 28 * side, 122)]
        self.cloth(*(c if side < 0 else [c[1], c[0], c[3], c[2]]), cols, 16, 5, 7, .35, strip=2)
        for i in range(5):                                   # baskets of spice and fruit
            bx, by = x - 54 + i * 27, y + self.rnd.uniform(-6, 6)
            self.lathe(bx, by, 38, [(7, 0), (9.6, 7), (10.4, 9), (9.4, 9)], (.62, .47, .30), RUG, 14)
            g = self.rnd.choice((SAFFRON, (.62, .16, .10), (.42, .46, .20), (.74, .36, .12), (.50, .30, .20)))
            self.lathe(bx, by, 45, [(9.4, 0), (7, 4), (3.5, 7.4), (.1, 8.6)], g, SAND, 14)

    def palm(self, x, y, z, h, seed, solid=True):
        r = random.Random(seed)
        lx, ly = r.uniform(-.10, .10), r.uniform(-.10, .10)
        pr = []
        n = int(h / 9)
        for i in range(n + 1):
            k = i / n
            pr += [(10 - 4.2 * k, k * h), (11.6 - 4.6 * k, k * h + 5)]
        self.lathe(x, y, z, pr, (.46, .36, .26), RUG, 11, (lx, ly))
        tx, ty, tz = x + lx * h, y + ly * h, z + h + 4
        for i in range(17):
            a = i * 2.39996 + r.uniform(-.2, .2)
            rise = .95 - i * .085 + r.uniform(-.08, .08)
            ln = r.uniform(104, 136)
            c, s = cos(a), sin(a)
            pts = []
            for j in range(12):
                k = j / 11
                pts.append((tx + c * ln * k * (1 - .15 * k), ty + s * ln * k * (1 - .15 * k), tz + ln * (rise * k - 1.05 * k * k), k))
            col = mix((.24, .34, .12), (.44, .46, .20), r.random() * .8 if i < 13 else 1.0)
            for j in range(11):
                p, q = pts[j], pts[j + 1]
                self.verts_strip(p, q, c, s, col)
                for e in (-1, 1):
                    for m in (0, .5):                         # leaflets
                        b = tuple(p[i2] + (q[i2] - p[i2]) * m for i2 in range(3))
                        L = 31 * sin(pi * min(1, .12 + (j + m) / 12.5)) + 4
                        d = (c * .62 - s * e * .78, s * .62 + c * e * .78)
                        tip = (b[0] + d[0] * L, b[1] + d[1] * L, b[2] - L * .42)
                        w2 = (c * 2.3, s * 2.3)
                        nn = (-s * e * .35, c * e * .35, .87)
                        kk = p[3] ** 1.5
                        self.tri((b[0] - w2[0], b[1] - w2[1], b[2]), (b[0] + w2[0], b[1] + w2[1], b[2]), tip, nn, nn, nn, col, LEAF, (kk, j), (kk, j), (kk + .22, j))
        for i in range(7):
            a = i * .9
            self.lathe(tx + cos(a) * 9, ty + sin(a) * 9, tz - 13, [(.1, 0), (4, 3), (4.6, 7), (.4, 11)], (.52, .27, .10), PLASTER, 8)
        if solid:
            self.solid(x - 8, y - 8, z, x + 8, y + 8, z + h)

    def verts_strip(self, p, q, c, s, col):
        w = 1.7
        n = (0, 0, 1)
        kp, kq = p[3] ** 1.5, q[3] ** 1.5
        self.quad((p[0] - s * w, p[1] + c * w, p[2]), (p[0] + s * w, p[1] - c * w, p[2]), (q[0] + s * w, q[1] - c * w, q[2]), (q[0] - s * w, q[1] + c * w, q[2]),
                  n, mix(col, (.6, .55, .3), .5), LEAF, None, [(kp, 0), (kp, 0), (kq, 0), (kq, 0)])

    def shrub(self, x, y, z=0, k=1.0):
        r = self.rnd
        col = mix((.36, .40, .20), (.55, .50, .30), r.random())
        for i in range(34):
            a, e = r.uniform(0, 2 * pi), r.uniform(.25, 1.2)
            L = r.uniform(14, 30) * k
            t = (x + cos(a) * cos(e) * L, y + sin(a) * cos(e) * L, z + sin(e) * L)
            w = (-sin(a) * 1.6 * k, cos(a) * 1.6 * k)
            self.tri((x - w[0], y - w[1], z - 2), (x + w[0], y + w[1], z - 2), t, *((cos(a) * .4, sin(a) * .4, .82),) * 3, col, LEAF, (0, 0), (0, 0), (.22, 0))

    def stones(self, x, y, n, spread, size=(3, 9)):
        r = self.rnd
        for _ in range(n):
            px, py, k = x + r.gauss(0, spread), y + r.gauss(0, spread), r.uniform(*size)
            self.lathe(px, py, -k * .35, [(k * .7, 0), (k, k * .4), (k * .75, k * .85), (.1, k * 1.05)], mix(STONE, GREY, r.random()), CLIFF, 7, wob=.7)

    # --- land
    def ground(self, X, Y, pit, blocks, pave):
        S = 60
        nx, ny = int(2 * X / S), int(2 * Y / S)
        H = lambda x, y: -1.2 + 2.6 * (fbm(x * .006 + 9, y * .006) - .5) + 1.2 * (noise(x * .03, y * .03) - .5)
        G = {}
        def V(i, j):
            if (i, j) not in G:
                x, y = -X + i * S, -Y + j * S
                x, y = (min(max(x, -X), X), min(max(y, -Y), Y))
                n = (H(x - 20, y) - H(x + 20, y), H(x, y - 20) - H(x, y + 20), 40.0)
                ln = sqrt(sum(c * c for c in n))
                G[i, j] = ((x, y, H(x, y)), tuple(c / ln for c in n), (pave(x, y), noise(x * .004 + 40, y * .004)))
            return G[i, j]
        for i in range(nx):
            for j in range(ny):
                x, y = -X + i * S, -Y + j * S
                if pit[0] <= x + 1 and x + S <= pit[2] + 1 and pit[1] <= y + 1 and y + S <= pit[3] + 1:
                    continue
                if any(a <= x and x + S <= c and b <= y and y + S <= d for a, b, c, d in blocks):
                    continue
                q = (V(i, j), V(i + 1, j), V(i + 1, j + 1), V(i, j + 1))
                self.quad(*(k[0] for k in q), None, SANDC, GROUND, [k[1] for k in q], [k[2] for k in q])

    def dunes(self, X, Y):
        A, R = 120, 40
        def H(x, y, k):
            r = min(1, (k - 1) / 3.0)
            d = abs(2 * noise(x * .00042 + 3 + .5 * noise(x * .0011, y * .0009), y * .00023 + 8) - 1)
            e = abs(2 * noise(x * .0015 + 30, y * .0008) - 1)
            return -5 + r * ((1 - d) ** 2 * 620 + (1 - e) * 90 - 120) * min(1.6, .35 + k * .12)
        rows = []
        for j in range(R + 1):
            k = .985 * 1.092 ** j
            row = []
            for i in range(A + 1):
                a = 2 * pi * (i % A) / A
                c, s = cos(a), sin(a)
                q = (abs(c) ** 7 + abs(s) ** 7) ** (-1 / 7)
                q = q + (1 - q) * min(1, j / 16)
                f = lambda dx, dy: H(x + dx, y + dy, hypot((x + dx) / X, (y + dy) / Y) if j > 15 else k)
                x, y = c * X * k * q, s * Y * k * q
                if j > 0:
                    y *= 1 + min(1, j / 20) * (X / Y - 1)
                e = 20 + 12 * j
                z = f(0, 0) if j else -8
                n = ((f(-e, 0) - f(e, 0)), (f(0, -e) - f(0, e)), 2.0 * e)
                ln = sqrt(sum(c2 * c2 for c2 in n))
                row.append(((x, y, z), tuple(c2 / ln for c2 in n)))
            rows.append(row)
        for p, q in zip(rows, rows[1:]):
            for i in range(A):
                a, b, c, d = p[i], q[i], q[i + 1], p[i + 1]
                self.quad(a[0], b[0], c[0], d[0], None, SANDC, SAND, (a[1], b[1], c[1], d[1]))

    def mesa(self, x, y, r, h, seed):
        S, prof = 56, ((1.75, -.12), (1.45, .10), (1.22, .24), (1.10, .34), (1.04, .52), (1.05, .56), (.97, .60), (.94, .82), (.90, .97), (.84, 1.0), (.4, 1.03), (0, 1.04))
        rows = []
        for jj, (k, z) in enumerate(prof):
            row = []
            for i in range(S + 1):
                a = 2 * pi * (i % S) / S
                w = .62 + .75 * fbm(cos(a) * 1.9 + seed, sin(a) * 1.9 + seed * 2, 4) + (.13 * noise((i % S) * .8, seed + jj * .25) if 1 < jj < 10 else 0)
                zz = z * h * (1 + .12 * (noise(cos(a) * 1.3 + seed, sin(a) * 1.3) - .5))
                row.append((x + cos(a) * r * k * w, y + sin(a) * r * k * w, zz))
            rows.append(row)
        def N(j, i):
            a, b = rows[j][(i + 1) % S], rows[j][(i - 1) % S]
            c, d = rows[min(j + 1, len(rows) - 1)][i % S], rows[max(0, j - 1)][i % S]
            u, v = [a[k] - b[k] for k in range(3)], [c[k] - d[k] for k in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            ln = sqrt(sum(k * k for k in n))
            return tuple(k / ln for k in n) if ln > 1e-6 else (0, 0, 1)
        NN = [[N(j, i) for i in range(S)] for j in range(len(rows))]
        for j in range(len(rows) - 1):
            for i in range(S):
                k = (i + 1) % S
                self.quad(rows[j][i], rows[j][k], rows[j + 1][k], rows[j + 1][i], None, (.74, .50, .36) if j > 1 else (.80, .62, .44), CLIFF,
                          (NN[j][i], NN[j][k], NN[j + 1][k], NN[j + 1][i]))


def saffron_wells():
    w = Town('Saffron Wells')
    rnd = w.rnd
    X, Y = 2700, 2100
    PX, PY, D = 660, 420, 96                              # the well: half sizes and depth
    # floor, with a hole for the well
    for b in ((-X, -Y, X, -PY), (-X, PY, X, Y), (-X, -PY, -PX, PY), (PX, -PY, X, PY)):
        w.solid(b[0], b[1], -60, b[2], b[3], 0)
    w.solid(-PX, -PY, -D - 60, PX, PY, -D)
    n = 6
    for i in range(n):
        z, k = -D + 16 * (n - i), 30 * (i + 1)
        for x0, y0, x1, y1 in ((-PX, -PY, PX, -PY + k), (-PX, PY - k, PX, PY), (-PX, -PY + k, -PX + k, PY - k), (PX - k, -PY + k, PX, PY - k)):
            w.solid(x0, y0, -D - 20, x1, y1, z - 16)
            w.cube(x0, y0, z - 34, x1, y1, z - 16, mix(STONE, BONE, .2 * (i % 2)), ASHLAR, 2)
    for x0, y0, x1, y1 in ((-PX - 26, -PY - 26, PX + 26, -PY), (-PX - 26, PY, PX + 26, PY + 26), (-PX - 26, -PY, -PX, PY), (PX, -PY, PX + 26, PY)):
        w.cube(x0, y0, -18, x1, y1, .8, STONE, ASHLAR, 2)
    q = 488
    w.quad((-q, -248, -D), (q, -248, -D), (q, 248, -D), (-q, 248, -D), (0, 0, 1), STONE, PAVING)
    # basin with water, tiled rim and a brass bowl on a column
    for x in (-250, 250):
        r = 92
        w.lathe(x, 0, -D, [(r + 12, 0), (r + 12, 22), (r + 15, 24), (r + 15, 29), (r, 29), (r - 2, 24), (r - 2, 4)], (.90, .92, .90), TILE, 40)
        w.lathe(x, 0, -D + 21, [(r - 1, 0), (.1, .01)], (.10, .30, .32), WATER, 40)
        w.lathe(x, 0, -D, [(18, 0), (18, 10), (11, 15), (9, 40), (12, 58), (30, 66), (33, 70), (30, 70), (26, 67), (.1, 66)], STONE, ASHLAR, 24)
        w.lathe(x, 0, -D + 68.5, [(29, 0), (.1, .01)], (.10, .30, .32), WATER, 24)
        k = (r + 13) * .72
        w.solid(x - r - 13, -k * .55, -D, x + r + 13, k * .55, -D + 29)
        w.solid(x - k * .55, -r - 13, -D, x + k * .55, r + 13, -D + 29)
        w.solid(x - k, -k, -D, x + k, k, -D + 29)
        w.solid(x - 16, -16, -D, x + 16, 16, -D + 66)
    # north and south terraces joined by the aqueduct, each with a lamp-lit passage underneath
    T = 160
    for s in (1, -1):
        F = lambda a, b: tuple(sorted((a * s, b * s)))
        y0, y1 = F(500, 760)
        col = (OCHRE, ROSE)[s < 0]
        for x0, x1 in ((-400, -84), (84, 400)):
            w.solid(x0, y0, -10, x1, y1, T)
            w.cube(x0, y0, -10, x1, y1, T, col, PLASTER, 4)
            w.plan.append((x0, y0, x1, y1))
        w.solid(-84, y0, 122, 84, y1, T)
        w.cube(-85, y0, 122, 85, y1, T, col, PLASTER, 0)
        for e in (y0, y1):
            w.arch(-84, 84, 123, (y0 - 1, y0 + 26) if e == y0 else (y1 - 26, y1 + 1), col, PLASTER, True)
        for x in (-86, 82):
            w.cube(x, y0 + 26, 0, x + 4, y1 - 26, 30, STONE, ASHLAR, 1)
        for i in range(5):
            yy = y0 + 45 + i * 42
            w.cube(-86, yy - 4, 112, 86, yy + 4, 122, WOODC, PLANK, 1.2)
        w.lantern(0, y0 + 85, 84, radius=460, power=1.5)
        w.lantern(0, y1 - 75, 84, radius=460, power=1.5)
        w.cube(-402, y0 - 2, T - 1, 402, y1 + 2, T + 1.2, STONE, PAVING, .5)
        # parapets with a gap where the aqueduct meets the terrace
        ye = F(500, 512)
        for x0, x1 in ((-400, -78), (78, 400)):
            w.cube(x0, ye[0], T, x1, ye[1], T + 30, col, PLASTER, 3, True)
            w.cube(x0 - 1, ye[0] - 2, T + 30, x1 + 1, ye[1] + 2, T + 34, STONE, ASHLAR, 1.2)
        ye = F(748, 760)
        for x0, x1 in ((-400, -210), (-120, 120), (210, 400)):
            w.cube(x0, ye[0], T, x1, ye[1], T + 30, col, PLASTER, 3, True)
            w.cube(x0 - 1, ye[0] - 2, T + 30, x1 + 1, ye[1] + 2, T + 34, STONE, ASHLAR, 1.2)
        for sx in (-1, 1):                                    # stairs up from both ends
            a, b = sorted((sx * 400, sx * 700))
            y2, y3 = F(560, 700)
            w.stairs(a, b, y2, y3, T, 10, -sx)
            for q0, q1 in (F(546, 560), F(700, 714)):
                w.cube(a, q0, -4, b, q1, 34, col, PLASTER, 3, True)
        w.sacks(-250, s * 540, T, 4)
        w.crate(290, s * 700, T, 20, .3)
        w.crate(330, s * 660, T, 16, .9)
    w.cube(-74, -512, 132, 74, 512, T, STONE, ASHLAR, 3, True)
    for x in (-74, 62):
        w.cube(x, -500, T, x + 12, 500, T + 16, STONE, ASHLAR, 2.5, True)
    for y in (-330, 0, 330):
        w.cube(-70, y - 26, -D, 70, y + 26, 134, STONE, ASHLAR, 3, True)
        w.cube(-78, y - 34, -D, 78, y + 34, -D + (22 if y == 0 else 60), STONE, ASHLAR, 3, True)
    for a, b in ((-304, -26), (26, 304), (-500, -356), (356, 500)):
        w.arch(a, b, 133, (-71, 71), STONE, ASHLAR, False)
    # buildings beside the well: hollow rooms on the inner side, solid blocks further out
    for sx in (-1, 1):
        M = lambda a, b: tuple(sorted((a * sx, b * sx)))
        east = sx > 0
        for s in (1, -1):
            F = lambda a, b: tuple(sorted((a * s, b * s)))
            col = ((LIME, OCHRE), (ROSE, BONE))[s < 0][east]
            x0, x1 = M(860, 1180)
            y0, y1 = F(260, 760)
            H = 176
            d1, d2, win = F(430, 530), F(560, 660), F(320, 392)
            inner, outer = ((x0, x0 + 20), (x1 - 20, x1)) if east else ((x1 - 20, x1), (x0, x0 + 20))
            w.wall(inner[0], y0, inner[1], y1, -8, H, col, gaps=[(*d1, -8, 112), (*win, 44, 104)])
            w.wall(outer[0], y0, outer[1], y1, -8, H, col, gaps=[(*d2, -8, 112), (*win, 44, 104)])
            cx = (x0 + x1) / 2
            for e, gap in ((F(260, 280), ()), (F(740, 760), [(cx - 45, cx + 45, 44, 104)])):
                w.wall(x0 + 20, e[0], x1 - 20, e[1], -8, H, col, gaps=gap)
            w.cube(x0 - 6, y0 - 6, H, x1 + 6, y1 + 6, H + 16, col, PLASTER, 4, True)
            for b in ((x0 - 6, y0 - 6, x1 + 6, y0 + 8), (x0 - 6, y1 - 8, x1 + 6, y1 + 6), (x0 - 6, y0 + 8, x0 + 8, y1 - 8), (x1 - 8, y0 + 8, x1 + 6, y1 - 8)):
                w.cube(b[0], b[1], H + 16, b[2], b[3], H + 38, col, PLASTER, 4)
            w.plan.append((x0, y0, x1, y1))
            for i in range(9):
                yy = y0 + 48 + i * 50
                w.cube(x0 - 14, yy - 4.5, H - 13, x1 + 14, yy + 4.5, H - 3, WOODC, PLANK, 1.4)
            w.quad((x0 + 10, y0 + 10, .9), (x1 - 10, y0 + 10, .9), (x1 - 10, y1 - 10, .9), (x0 + 10, y1 - 10, .9), (0, 0, 1), STONE, PAVING)
            w.quad((cx - 78, s * 400 - 60, 1.8), (cx + 78, s * 400 - 60, 1.8), (cx + 78, s * 400 + 60, 1.8), (cx - 78, s * 400 + 60, 1.8), (0, 0, 1), (.60, .20, .15) if s > 0 else (.20, .30, .42), RUG)
            w.lantern(cx, s * 400, 122, radius=520, power=1.7)
            w.lantern(cx, s * 640, 122, radius=480, power=1.3)
            w.cube(cx - 40, *F(300, 330)[:1], 0, cx + 40, F(300, 330)[1], 30, WOODC, PLANK, 1.5, True)
            w.jar(cx - 100, s * 306, 0, .95)
            w.jar(cx + 104, s * 310, 0, 1.05)
            w.crate(cx + 90 * sx, s * 700, 0, 20, .15)
            if s > 0:
                w.windcatcher(cx, s * 420, H + 16, 170, col)
            elif east:
                w.lathe(cx, s * 470, H + 14, [(122, 0), (122, 22), (118, 26)], col, PLASTER, 28)
                w.lathe(cx, s * 470, H + 38, [(118 * cos(i * pi / 24), 120 * sin(i * pi / 24)) for i in range(13)], (.55, .75, .78), TILE, 40)
                w.rod((cx, s * 470, H + 156), (cx, s * 470, H + 196), 2.4, .5, (.78, .58, .27), METAL)
            # solid neighbour, with an alley between
            a, b = M(1340, 1720)
            w.house(a, *F(300, 760)[:1], b, F(300, 760)[1], (296, 250)[s < 0] - (24 if east else 0), ((ROSE, LIME), (OCHRE, LIME))[s < 0][east], 'nsew',
                    [('s' if s > 0 else 'n', (a + b) / 2 + 40), ('w' if east else 'e', s * 560)], (INDIGO, MOSS, RUST, INDIGO)[(s < 0) * 2 + east])
            # cloth across the alley
            p, q0 = M(1184, 1336)
            for i, yy in enumerate((380, 600)):
                c = (SAFFRON, BONE, RUST, INDIGO)[(i + (s < 0) * 2 + east) % 4]
                w.cloth((p, s * yy - 60, 172), (q0, s * yy - 60, 186), (q0, s * yy + 60, 178), (p, s * yy + 60, 166), (c, mix(c, BONE, .7)), 10, 8, 22, 1.0, strip=2)
        # gate wall in front of the start yard
        a, b = M(1780, 1810)
        w.wall(a, -760, b, 760, -8, 210, BONE, gaps=[(-90, 90, -8, 150)])
        w.plan += [(a, -760, b, -90), (a, 90, b, 760)]
        for yy in (-400, -190, 190, 400):
            w.cube(a - 9, yy - 22, -8, b + 9, yy + 22, 224, BONE, PLASTER, 4)
        for i in range(34):
            yy = -740 + i * 44
            w.cube(a, yy - 13, 208, b, yy + 13, 232, BONE, PLASTER, 3)
        for yy in (-116, 116):
            w.lantern((a + b) / 2 - sx * 26, yy, 128, radius=380, power=1.1)
        # start yard
        bx = sx * 2060
        w.house(*M(2300, 2560)[:1], -700, M(2300, 2560)[1], 700, 320, (LIME, ROSE)[east], 'w' if east else 'e', [('w' if east else 'e', 0), ('w' if east else 'e', 420)], (RUST, INDIGO)[east])
        w.cart(sx * 1960, -520 * sx, sx)
        w.crate(sx * 1880, 330 * sx, 0, 24, .1)
        w.crate(sx * 1932, 342 * sx, 0, 20, .5)
        w.crate(sx * 1886, 328 * sx, 48, 16, .4)
        for i in range(3):
            w.barrel(sx * (2230 + (i % 2) * 14), 180 + i * 30)
        w.palm(sx * 2180, -330, 0, 250, 30 + east)
        w.palm(sx * 2210, 560, 0, 300, 40 + east)
        c = (SAFFRON, INDIGO)[east]
        w.cloth((bx - 150, -120, 190), (bx + 150, -120, 200), (bx + 150, 120, 200), (bx - 150, 120, 190), (c, BONE), 18, 10, 26, .9, strip=3)
        for px, py in ((-150, -120), (150, -120), (150, 120), (-150, 120)):
            w.rod((bx + px, py, 0), (bx + px, py, 204), 4, 3, WOODC, PLANK)
            w.solid(bx + px - 4, py - 4, 0, bx + px + 4, py + 4, 200)
        w.spawns[0 if sx < 0 else 1].extend((bx + (i % 4 - 1.5) * 74, -70 + (i // 4) * 130, 37, 180 if east else 0) for i in range(8))
        w.pickups.append(['health', (sx * 1020, 640, 24), 0.0])
        w.pickups.append(['ammo', (sx * 1020, -640, 24), 0.0])
        # end walls of the market street and caravan road
        for s in (1, -1):
            F = lambda a, b: tuple(sorted((a * s, b * s)))
            w.house(*M(1900, 2560)[:1], *F(1130, 1560)[:1], M(1900, 2560)[1], F(1130, 1560)[1], 270 + 50 * (s > 0), (OCHRE, BONE)[east], ('s' if s > 0 else 'n'), [('s' if s > 0 else 'n', sx * 2060)], (MOSS, RUST)[s > 0])
            w.house(*M(2300, 2560)[:1], *F(700, 1130)[:1], M(2300, 2560)[1], F(700, 1130)[1], 240, (BONE, OCHRE)[east], 'w' if east else 'e')
    # the market: houses along the north side, cloth roofs, stalls, lamps
    xs = [-1900, -1420, -980, -560, -90, 420, 900, 1380, 1900]
    for i, (a, b) in enumerate(zip(xs, xs[1:])):
        c = (LIME, ROSE, OCHRE, BONE)[i % 4]
        w.house(a, 1190 + 18 * (i % 3), b, 1600, (250, 330, 280, 220, 350, 260, 310, 240)[i], c, 's', [('s', (a + b) / 2 + 60 * (-1) ** i)], (INDIGO, RUST, MOSS)[i % 3], dome=(.45, .68, .74) if i == 4 else None)
        if i % 3 == 1:
            w.windcatcher((a + b) / 2 + 60, 1420, 325, 150, c)
    for i in range(7):
        x = -1290 + i * 430
        side = 1 if i % 2 else -1
        cols = ((SAFFRON, BONE), (RUST, BONE), (INDIGO, BONE), (MOSS, BONE))[i % 4]
        w.stall(x, 812 if side > 0 else 1140, side, cols)
        c = (RUST, SAFFRON, BONE, INDIGO, SAFFRON, MOSS, RUST)[i]
        x += 215
        if abs(x) < 1700:
            w.cloth((x - 105, 768, 176 + 8 * (i % 3)), (x + 105, 768, 184), (x + 105, 1190, 214), (x - 105, 1190, 206 + 8 * (i % 2)), (c, c, mix(c, BONE, .75)), 12, 14, 34, 1.2, strip=2)
            w.lantern(x, 980, 138, radius=430, power=1.2)
    for x, y in ((-1560, 960), (1560, 990), (-380, 900), (420, 1060)):
        w.crate(x, y, 0, 23, .25)
        w.crate(x + 50, y + 14, 0, 18, 1.0)
        w.crate(x + 6, y + 2, 46, 15, .6)
    for x, y in ((-760, 1160), (-722, 1168), (660, 800), (698, 792), (1240, 1160), (-1180, 800)):
        w.jar(x, y, 0, rnd.uniform(.9, 1.15), mix(CLAY, OCHRE, rnd.random() * .6))
    w.cart(1100, 960, 1)
    w.cart(-1000, 1000, -1)
    # caravan yard and road on the south
    xs = [-1900, -1300, -720, -240, 240, 720, 1300, 1900]
    for i, (a, b) in enumerate(zip(xs, xs[1:])):
        w.house(a, -1700, b, -1420 - 20 * (i % 2), (240, 300, 230, 290, 230, 320, 260)[i], (BONE, OCHRE, LIME)[i % 3], 'n', [('n', (a + b) / 2)], (MOSS, INDIGO, RUST)[i % 3], dome=(.80, .52, .30) if i == 3 else None)
    for sx in (-1, 1):
        a, b = sorted((sx * 700, sx * 726))
        w.wall(a, -1420, b, -760, -8, 190, OCHRE, gaps=[(-1010, -870, -8, 128), (-1330, -1230, -8, 118)])
        w.plan += [(a, -1420, b, -1330), (a, -1230, b, -1010), (a, -870, b, -760)]
        # shaded arcade inside the yard
        for i in range(5):
            y = -1370 + i * 130
            x = sx * 560
            w.cube(x - 13, y - 13, 0, x + 13, y + 13, 118, OCHRE, PLASTER, 3, True)
            w.cube(x - 17, y - 17, 0, x + 17, y + 17, 14, STONE, ASHLAR, 2)
            w.cube(x - 17, y - 17, 106, x + 17, y + 17, 118, STONE, ASHLAR, 2)
            if i < 4:
                w.arch(y + 13, y + 117, 140, (x - 11, x + 11), OCHRE, PLASTER, False)
        a, b = sorted((sx * 548, sx * 706))
        w.cube(a, -1420, 139, b, -820, 158, OCHRE, PLASTER, 3, True)
        for i in range(12):
            y = -1400 + i * 50
            w.cube(a + 14, y - 4, 130, b, y + 4, 139, WOODC, PLANK, 1)
        w.lantern(sx * 640, -1300, 100, radius=420, power=1.3)
        w.lantern(sx * 640, -950, 100, radius=420, power=1.3)
        w.sacks(sx * 330, -1010, 0, 4, pi / 2)
        w.crate(sx * 440, -1240, 0, 24, .2)
        w.crate(sx * 440, -1190, 0, 20, .7)
        w.crate(sx * 1000, -930, 0, 24, .4)
        w.crate(sx * 1050, -900, 0, 19, .1)
        w.crate(sx * 1500, -1130, 0, 24, 1.1)
        w.crate(sx * 1450, -1150, 0, 18, .2)
        w.barrel(sx * 1240, -1370)
        w.barrel(sx * 1268, -1384)
        w.house(*sorted((sx * 1250, sx * 1650))[:1], -1180 - 60, sorted((sx * 1250, sx * 1650))[1], -1180, 74, OCHRE, '', trim=False)
        w.palm(sx * 860, -1320, 0, 280, 5 + sx)
        w.palm(sx * 1160, -1280, 0, 230, 8 + sx)
        w.palm(sx * 610, 470, 0, 270, 12 + sx, True)
        w.palm(sx * 770, -455, 0, 300, 16 + sx, True)
        w.shrub(sx * 640, 474), w.shrub(sx * 800, -440), w.shrub(sx * 880, -1290)
        w.sacks(sx * 780, 40, 0, 4, pi / 2)
        w.crate(sx * 1250, 60, 0, 24, .3)
        w.crate(sx * 1290, 20, 0, 19, .8)
        w.crate(sx * 1255, 56, 48, 15, 1.2)
        w.sacks(sx * 1560, -120, 0, 4, 0)
        w.barrel(sx * 1500, 262), w.barrel(sx * 1474, 268)
        w.jar(sx * 1110, 236, 0, 1.0), w.jar(sx * 1146, 230, 0, .9)
        w.crate(sx * 360, -170, -D, 20, .5)
        w.crate(sx * 330, 190, -D, 20, .2)
        w.jar(sx * 430, 205, -D, 1.0)
        # laundry line across the mid street
        for yy, k in ((262, 1), ):
            p, q = (sx * 1186, 250, 168), (sx * 1700, 296, 186)
            w.rod(p, q, .5, .5, IRON, METAL, 4)
    # trough and cart in the yard
    w.cube(-70, -1130, 0, 70, -1090, 26, STONE, ASHLAR, 2.5, True)
    w.quad((-62, -1124, 26.4), (62, -1124, 26.4), (62, -1096, 26.4), (-62, -1096, 26.4), (0, 0, 1), (.10, .30, .32), WATER)
    w.cart(-120, -1290, 1)
    w.palm(150, -1240, 0, 310, 21)
    w.palm(-210, -930, 0, 260, 23)
    # laundry
    for (x, y, ang, z, n) in ((1260, 420, 0, 150, 3), (-1260, -420, 0, 150, 3), (300, -1080, 0, 0, 0)):
        for i in range(n):
            a = x - 50 + i * 40
            c = rnd.choice((BONE, LIME, SAFFRON, INDIGO, ROSE))
            w.cloth((a, y, z), (a + 30, y, z), (a + 30, y + 2, z - 46), (a, y + 2, z - 46), (c,), 4, 5, 0, .8)
    # outer wall and skyline beyond the playable streets
    for b in ((-X, 1600, X, 1640), (-X, -1740, X, -1700), (-2600, -1740, -2560, 1640), (2560, -1740, 2600, 1640)):
        w.solid(b[0], b[1], -20, b[2], b[3], 900)
    w.solid(-X, -Y, 900, X, Y, 940)
    for i in range(20):
        x = -2300 + (i % 10) * 510 + rnd.uniform(-60, 60)
        y = (1660 if i < 10 else -2020) + rnd.uniform(0, 40)
        h = rnd.uniform(210, 420)
        c = rnd.choice((LIME, OCHRE, ROSE, BONE))
        w.house(x - rnd.uniform(130, 220), y, x + rnd.uniform(130, 220), y + rnd.uniform(200, 300), h, c, '', solid=False, dome=(.45, .68, .74) if i in (3, 16) else None)
        if i % 3 == 0:
            w.windcatcher(x, y + 120, h, rnd.uniform(120, 200), c)
    for i in range(9):
        a = i * .7 + .3
        w.palm(cos(a) * 3100, sin(a) * 2450, -4, rnd.uniform(230, 330), 60 + i, False)
    streets = lambda x, y: max(0, 1 - max(0, abs(y - 975) - 170) / 90) if y > 700 else \
        max(0, 1 - max(0, hypot(max(0, abs(x) - 900), max(0, abs(y) - 420))) / 160) if y > -760 else \
        max(0, 1 - max(0, abs(x) - 520) / 120) * max(0, 1 - max(0, abs(y + 1100) - 260) / 90)
    pave = lambda x, y: max(0.0, min(1.0, streets(x, y) * 1.15 - .55 + 1.0 * (fbm(x * .0055 + 3, y * .0055) - .25)))
    w.ground(X, Y, (-PX, -PY, PX, PY), w.plan, pave)
    w.dunes(X, Y)
    for i in range(13):
        a = i * 2 * pi / 13 + rnd.uniform(-.15, .15)
        d = rnd.uniform(15000, 26000)
        w.mesa(cos(a) * d, sin(a) * d, rnd.uniform(1900, 4200), rnd.uniform(1500, 3400), i * 3.7)
    for x, y in ((-1700, 850), (1690, 880), (-760, -800), (820, -1000), (-1330, -250), (1330, 250), (-730, 300), (740, 420), (300, -1380), (1880, -640), (-1880, 640)):
        w.stones(x, y, 9, 46)
        w.shrub(x + rnd.uniform(-30, 30), y + rnd.uniform(-30, 30), 0, .7)
    for x, y in ((0, 980), (0, -1180)):
        w.pickups.append(['armour', (x, y, 26), 0.0])
    w.pickups += [['awp', (0, 700, T + 26), 0.0], ['ak47', (0, -700, T + 26), 0.0], ['health', (-430, -180, -D + 24), 0.0], ['health', (430, 180, -D + 24), 0.0], ['m3', (0, 200, -D + 26), 0.0]]
    # places bots walk between: well floor, bridge, streets, rooms
    N = [(0, 150, -D), (0, -150, -D), (150, 160, -D), (-150, -160, -D), (430, 0, -D), (-430, 0, -D), (0, 460, 0), (0, -460, 0), (0, 630, 0), (0, -630, 0), (0, 980, 0), (0, -960, 0),
         (0, 640, T), (0, -640, T), (0, 0, T), (0, 330, T), (0, -330, T), (300, 620, T), (-300, 620, T), (300, -620, T), (-300, -620, T)]
    for sx in (-1, 1):
        N += [(sx * x, y, 0) for x, y in ((760, 630), (760, -630), (730, 300), (730, -300), (740, 140), (740, -80), (940, 0), (1140, -60), (1260, 200), (1260, -170), (1260, 640), (1260, -640), (1410, 170), (1420, -40), (1660, 60), (1880, 0), (2060, 0),
              (1000, 480), (1000, -480), (1120, 610), (1120, -610), (1260, 980), (1260, -850), (780, 480), (780, -480), (780, 970), (780, -940), (500, 960), (260, 1000), (1480, 1010), (1720, 960), (1740, -950), (1500, -900), (2060, 900), (2060, -900), (2030, 450), (2060, -400),
              (600, -940), (350, -900), (250, -1150), (640, -1280), (820, -1270), (1000, -1100), (1050, -1340), (460, 460), (460, -460))]
    w.spots = N
    w.links = LINKS
    w.nodes = [(x, y) for x, y, _ in N]
    w.bounds = ((-2600, -1760, -110), (2600, 1660, 520))
    w.ready()
    return w.done()


def _ready(w):
    """Next step from every node to every other, by breadth-first search."""
    n = len(w.spots)
    near = [[] for _ in range(n)]
    for a, b in w.links:
        near[a].append(b)
    w.hop = []
    back = [[] for _ in range(n)]
    for a, b in w.links:
        back[b].append(a)
    for goal in range(n):
        to = [-1] * n
        to[goal] = goal
        q = [goal]
        for b in q:
            for a in back[b]:
                if to[a] < 0:
                    to[a] = b
                    q.append(a)
        w.hop.append(to)


Town.ready = _ready
LINKS = [(0,2),(0,3),(0,65),(0,111),(1,2),(1,3),(1,66),(1,112),(2,0),(2,1),(2,3),(2,4),(2,8),(2,111),(3,0),(3,1),(3,2),(3,5),(3,9),(3,66),(4,0),(4,1),(4,2),(4,69),(4,70),(4,71),(4,72),(4,112),(5,0),(5,1),(5,3),(5,23),(5,24),(5,25),(5,26),(5,66),(6,2),(6,8),(6,65),(6,111),(7,3),(7,9),(7,66),(7,112),(8,6),(8,65),(8,111),(9,7),(9,11),(9,59),(9,66),(9,105),(9,112),(10,49),(10,95),(11,9),(11,60),(11,105),(11,106),(12,15),(12,17),(12,18),(12,49),(12,65),(12,95),(12,111),(13,16),(13,19),(13,20),(13,59),(13,66),(13,105),(13,112),(14,4),(14,5),(14,15),(14,16),(15,4),(15,5),(15,12),(15,14),(15,65),(15,111),(16,4),(16,5),(16,13),(16,14),(16,66),(16,112),(17,10),(17,12),(17,15),(17,67),(17,90),(17,94),(17,111),(18,10),(18,12),(18,15),(18,21),(18,44),(18,48),(18,65),(19,11),(19,13),(19,16),(19,68),(19,91),(19,104),(19,112),(20,11),(20,13),(20,16),(20,22),(20,45),(20,58),(20,66),(21,18),(21,38),(21,44),(21,46),(21,48),(21,65),(22,20),(22,39),(22,43),(22,45),(22,47),(22,58),(22,59),(22,63),(22,66),(23,5),(23,25),(23,27),(23,28),(23,38),(23,44),(23,65),(24,5),(24,22),(24,26),(24,27),(24,28),(24,30),(24,39),(24,66),(25,5),(25,23),(25,26),(25,27),(25,29),(25,38),(25,65),(26,5),(26,24),(26,25),(26,27),(26,28),(26,30),(26,66),(27,23),(27,24),(27,25),(27,26),(27,28),(27,29),(27,33),(27,44),(28,23),(28,24),(28,26),(28,27),(28,29),(28,30),(28,34),(29,25),(29,27),(29,28),(29,31),(29,33),(29,34),(29,40),(30,24),(30,26),(30,28),(30,32),(30,33),(30,34),(30,41),(31,29),(31,33),(31,38),(31,40),(31,42),(31,50),(32,30),(32,39),(32,41),(32,43),(32,53),(32,63),(33,27),(33,29),(33,30),(33,31),(33,34),(33,35),(33,40),(34,28),(34,29),(34,30),(34,33),(34,35),(34,36),(35,33),(35,34),(35,36),(36,34),(36,35),(36,37),(36,56),(36,57),(37,36),(37,56),(37,57),(38,31),(38,40),(38,44),(39,32),(39,41),(39,45),(40,31),(40,38),(40,44),(40,50),(41,32),(41,39),(41,45),(41,53),(42,31),(42,50),(43,22),(43,32),(43,41),(43,53),(43,63),(43,64),(44,21),(44,23),(44,27),(44,29),(44,38),(44,40),(45,22),(45,24),(45,27),(45,39),(45,41),(45,66),(46,21),(46,48),(47,22),(47,58),(47,61),(47,62),(47,63),(47,64),(48,21),(48,46),(48,49),(49,10),(49,48),(50,31),(50,40),(50,42),(50,51),(51,50),(51,54),(52,53),(52,55),(53,32),(53,41),(53,43),(53,52),(53,63),(54,51),(54,56),(55,52),(55,57),(56,35),(56,36),(56,37),(56,54),(57,36),(57,37),(57,55),(58,22),(58,47),(58,59),(58,60),(58,61),(58,62),(58,63),(59,9),(59,22),(59,58),(59,60),(59,61),(60,11),(60,58),(60,59),(60,106),(61,47),(61,58),(61,59),(61,62),(61,63),(62,47),(62,58),(62,61),(62,63),(62,64),(63,22),(63,32),(63,43),(63,47),(63,53),(63,58),(63,61),(63,62),(63,64),(64,43),(64,47),(64,62),(64,63),(65,0),(65,6),(65,8),(65,21),(65,23),(65,25),(66,1),(66,3),(66,5),(66,7),(66,9),(66,22),(66,24),(66,26),(67,17),(67,84),(67,90),(67,92),(67,94),(67,111),(68,19),(68,85),(68,89),(68,91),(68,93),(68,104),(68,105),(68,109),(68,112),(69,4),(69,71),(69,73),(69,74),(69,84),(69,90),(69,111),(70,4),(70,68),(70,72),(70,73),(70,74),(70,76),(70,85),(70,112),(71,4),(71,69),(71,72),(71,73),(71,75),(71,84),(71,111),(72,4),(72,70),(72,71),(72,73),(72,74),(72,76),(72,112),(73,69),(73,70),(73,71),(73,72),(73,74),(73,75),(73,79),(73,90),(74,69),(74,70),(74,72),(74,73),(74,75),(74,76),(74,80),(75,71),(75,73),(75,74),(75,77),(75,79),(75,80),(75,86),(76,70),(76,72),(76,74),(76,78),(76,79),(76,80),(76,87),(77,75),(77,79),(77,84),(77,86),(77,88),(77,96),(78,76),(78,85),(78,87),(78,89),(78,99),(78,109),(79,73),(79,75),(79,76),(79,77),(79,80),(79,81),(79,86),(80,74),(80,75),(80,76),(80,79),(80,81),(80,82),(81,79),(81,80),(81,82),(82,80),(82,81),(82,83),(82,102),(82,103),(83,82),(83,102),(83,103),(84,77),(84,86),(84,90),(85,78),(85,87),(85,91),(86,77),(86,84),(86,90),(86,96),(87,78),(87,85),(87,91),(87,99),(88,77),(88,96),(89,68),(89,78),(89,87),(89,99),(89,109),(89,110),(90,67),(90,69),(90,73),(90,75),(90,84),(90,86),(91,68),(91,70),(91,73),(91,85),(91,87),(91,112),(92,67),(92,94),(93,68),(93,104),(93,107),(93,108),(93,109),(93,110),(94,67),(94,92),(94,95),(95,10),(95,94),(96,77),(96,86),(96,88),(97,100),(98,99),(98,101),(99,78),(99,87),(99,89),(99,98),(99,109),(100,97),(100,102),(101,98),(101,103),(102,81),(102,82),(102,83),(102,100),(103,82),(103,83),(103,101),(104,68),(104,93),(104,105),(104,106),(104,107),(104,108),(104,109),(105,9),(105,11),(105,68),(105,104),(105,106),(105,107),(106,11),(106,60),(106,104),(106,105),(107,93),(107,104),(107,105),(107,108),(107,109),(108,93),(108,104),(108,107),(108,109),(108,110),(109,68),(109,78),(109,89),(109,93),(109,99),(109,104),(109,107),(109,108),(109,110),(110,89),(110,93),(110,108),(110,109),(111,0),(111,2),(111,6),(111,8),(111,67),(111,69),(111,71),(112,1),(112,4),(112,7),(112,9),(112,68),(112,70),(112,72)]

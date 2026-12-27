"""Convex-brush collision and arcade-shooter movement: ground friction, air
strafing, bunny hopping and sliding ("surfing") on faces too steep to stand on.

Units: 1 unit is about an inch, z is up. Entity position is the hull centre."""
from math import sqrt, floor

STAND, DUCK, POINT = 0, 1, 2
HULLS = ((16.0, 16.0, 36.0), (16.0, 16.0, 18.0), (0.0, 0.0, 0.0))
EPS = 0.03125
CELL = 1024.0

GRAVITY = 800.0
FRICTION = 4.0
STOP_SPEED = 100.0
ACCEL = 10.0
AIR_ACCEL = 100.0
AIR_CAP = 30.0          # the cap that makes air strafing work
JUMP_SPEED = 268.3      # clears about 45 units
STEP = 18.0
FLOOR_Z = 0.7           # normals flatter than this are walkable, steeper ones surf
MAX_AXIS_SPEED = 2000.0


class Brush:
    """Convex solid from a point cloud. `uv` optionally maps a point to texture coords."""

    def __init__(self, pts, color=(1, 1, 1), mat=0, uv=None, solid=True):
        self.pts = pts = [tuple(float(c) for c in p) for p in pts]
        self.color, self.mat, self.uv, self.solid = color, mat, uv or {}, solid
        self.mins = tuple(min(p[i] for p in pts) for i in range(3))
        self.maxs = tuple(max(p[i] for p in pts) for i in range(3))
        self.faces = []                       # (normal, d, ordered points)
        n = len(pts)
        for i in range(n):
            for j in range(i + 1, n):
                for k in range(j + 1, n):
                    self._try_face(pts[i], pts[j], pts[k])
        planes = []
        for a in range(3):                    # axial planes first: cheap early reject
            lo, hi = [0.0] * 3, [0.0] * 3
            hi[a], lo[a] = 1.0, -1.0
            planes += [(*hi, self.maxs[a]), (*lo, -self.mins[a])]
        for (nx, ny, nz), d, _ in self.faces:
            if max(abs(nx), abs(ny), abs(nz)) < 0.99999:
                planes.append((nx, ny, nz, d))
        self.hulls = [[(nx, ny, nz, d + abs(nx) * hx + abs(ny) * hy + abs(nz) * hz)
                       for nx, ny, nz, d in planes] for hx, hy, hz in HULLS]
        self.draw = self.faces

    def loosen(self, pad=48.0):
        """Give joined pieces room to overlap: caps from the real faces, slack bounds."""
        self.hulls = [[(nx, ny, nz, d + (pad if nz == 0 else 0)) for nx, ny, nz, d in hp[:6]] +
                      [(nx, ny, nz, d + abs(nx) * hx + abs(ny) * hy + abs(nz) * hz)
                       for (nx, ny, nz), d, _ in self.faces]
                      for hp, (hx, hy, hz) in zip(self.hulls, HULLS)]
        self.mins = (self.mins[0] - pad, self.mins[1] - pad, self.mins[2])
        self.maxs = (self.maxs[0] + pad, self.maxs[1] + pad, self.maxs[2])

    def set_cap(self, hull, cx, cy, d):
        """Move the vertical cap facing roughly (cx, cy) to plane distance d."""
        hp = self.hulls[hull]
        for i, (nx, ny, nz, _) in enumerate(hp):
            if i > 5 and abs(nz) < .02 and nx * cx + ny * cy > .999:
                hp[i] = (nx, ny, nz, d)

    def _try_face(self, a, b, c):
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = sqrt(nx * nx + ny * ny + nz * nz)
        if ln < 1e-3:
            return
        nx, ny, nz = nx / ln, ny / ln, nz / ln
        d = nx * a[0] + ny * a[1] + nz * a[2]
        side = [nx * p[0] + ny * p[1] + nz * p[2] - d for p in self.pts]
        if max(side) > 0.02:
            if min(side) < -0.02:
                return
            nx, ny, nz, d = -nx, -ny, -nz, -d
        for (mx, my, mz), e, _ in self.faces:
            if nx * mx + ny * my + nz * mz > 0.999999 and abs(e - d) < 0.05:
                return
        on = [p for p, s in zip(self.pts, side) if abs(s) <= 0.02]
        # order the points counter-clockwise around the normal
        from math import atan2
        cx, cy, cz = (sum(p[i] for p in on) / len(on) for i in range(3))
        ax, ay, az = on[0][0] - cx, on[0][1] - cy, on[0][2] - cz
        bx, by, bz = ny * az - nz * ay, nz * ax - nx * az, nx * ay - ny * ax
        on.sort(key=lambda p: atan2((p[0] - cx) * bx + (p[1] - cy) * by + (p[2] - cz) * bz,
                                    (p[0] - cx) * ax + (p[1] - cy) * ay + (p[2] - cz) * az))
        self.faces.append(((nx, ny, nz), d, on))


class Collider:
    def __init__(self, brushes):
        self.items = []
        self.grid = {}
        for b in brushes:
            if not b.solid:
                continue
            it = (*b.mins, *b.maxs, b)
            self.items.append(it)
            for cx in range(floor((b.mins[0] - 20) / CELL), floor((b.maxs[0] + 20) / CELL) + 1):
                for cy in range(floor((b.mins[1] - 20) / CELL), floor((b.maxs[1] + 20) / CELL) + 1):
                    self.grid.setdefault((cx, cy), []).append(it)

    def _near(self, x0, y0, x1, y1):
        a, b = floor(x0 / CELL), floor(x1 / CELL)
        c, d = floor(y0 / CELL), floor(y1 / CELL)
        if a == b and c == d:
            return self.grid.get((a, c), ())
        if (b - a + 1) * (d - c + 1) > 6:
            return self.items
        seen = {}
        for i in range(a, b + 1):
            for j in range(c, d + 1):
                for it in self.grid.get((i, j), ()):
                    seen[id(it)] = it
        return seen.values()

    def trace(self, sx, sy, sz, ex, ey, ez, hull=STAND):
        """Sweep a hull. Returns (fraction, normal or None, started_solid)."""
        hx, hy, hz = HULLS[hull]
        x0, x1 = (sx, ex) if sx < ex else (ex, sx)
        y0, y1 = (sy, ey) if sy < ey else (ey, sy)
        z0, z1 = (sz, ez) if sz < ez else (ez, sz)
        near = self._near(x0, y0, x1, y1)
        x0 -= hx + 1; y0 -= hy + 1; z0 -= hz + 1
        x1 += hx + 1; y1 += hy + 1; z1 += hz + 1
        best, normal, stuck = 1.0, None, False
        for ax, ay, az, bx, by, bz, br in near:
            if ax > x1 or bx < x0 or ay > y1 or by < y0 or az > z1 or bz < z0:
                continue
            enter, leave, hit, out = -1.0, 1.0, None, False
            for pl in br.hulls[hull]:
                nx, ny, nz, d = pl
                d1 = nx * sx + ny * sy + nz * sz - d
                d2 = nx * ex + ny * ey + nz * ez - d
                if d1 > 0:
                    out = True
                    if d2 >= EPS or d2 >= d1:
                        break
                    f = (d1 - EPS) / (d1 - d2)
                    if f < 0:
                        f = 0.0
                    if f > enter:
                        enter, hit = f, pl
                elif d2 > 0:
                    f = (d1 - EPS) / (d1 - d2)
                    if f < leave:
                        leave = f
            else:
                if not out:
                    stuck = True
                elif hit and enter < leave and enter < best:
                    best, normal = enter, hit
        return best, normal, stuck


class Mover:
    """A walking, jumping, surfing hull."""

    def __init__(self, col):
        self.col = col
        self.x = self.y = self.z = 0.0
        self.vx = self.vy = self.vz = 0.0
        self.ground = False
        self.ducked = False
        self.surf = 0.0              # >0 while in recent contact with a steep face
        self.jump_held = False
        self.auto_hop = True
        self.landed = 0.0            # impact speed of a landing this tick
        self.jumped = False

    @property
    def hull(self):
        return DUCK if self.ducked else STAND

    def speed(self):
        return sqrt(self.vx * self.vx + self.vy * self.vy)

    def place(self, x, y, z, v=(0.0, 0.0, 0.0)):
        self.x, self.y, self.z = float(x), float(y), float(z)
        self.vx, self.vy, self.vz = (float(c) for c in v)
        self.ground, self.surf = False, 0.0

    def step(self, dt, wx, wy, wspeed, jump=False, duck=False):
        """Advance one tick. (wx, wy) is a unit wish direction, wspeed the run speed."""
        self.landed, self.jumped = 0.0, False
        self.surf = max(0.0, self.surf - dt)
        self._duck(duck)
        self._ground()
        if jump and self.ground and (self.auto_hop or not self.jump_held):
            self.vz = JUMP_SPEED
            self.ground, self.jumped = False, True
        self.jump_held = jump
        if self.ground:
            if self.ducked:
                wspeed *= 0.333
            self._friction(dt)
            self._accelerate(wx, wy, wspeed, wspeed, ACCEL, dt)
            self.vz = 0.0
            self._walk(dt)
        else:
            self.vz -= GRAVITY * dt * 0.5
            self._accelerate(wx, wy, min(wspeed, AIR_CAP), wspeed, AIR_ACCEL, dt)
            self._slide(dt)
            self.vz -= GRAVITY * dt * 0.5
        m = MAX_AXIS_SPEED
        self.vx = max(-m, min(m, self.vx))
        self.vy = max(-m, min(m, self.vy))
        self.vz = max(-m, min(m, self.vz))
        fall = -self.vz
        was = self.ground
        self._ground()
        if self.ground and not was:
            self.landed = max(fall, 1.0)

    def _duck(self, want):
        if want and not self.ducked:
            self.ducked = True
            if self.ground:
                self.z -= 18.0
        elif self.ducked and not want:
            z = self.z + (18.0 if self.ground else 0.0)
            if not self.col.trace(self.x, self.y, z, self.x, self.y, z, STAND)[2]:
                self.ducked, self.z = False, z

    def _ground(self):
        if self.vz > 180.0:
            self.ground = False
            return
        f, n, stuck = self.col.trace(self.x, self.y, self.z, self.x, self.y, self.z - 2.0, self.hull)
        if stuck:                                  # nudge out of tight corners
            for up in (1, 4, 12, 24, 40):
                if not self.col.trace(self.x, self.y, self.z + up, self.x, self.y, self.z + up, self.hull)[2]:
                    self.z += up
                    break
            self.ground = False
        elif n and n[2] >= FLOOR_Z:
            self.ground = True
            self.z -= 2.0 * f
        else:
            self.ground = False
            if n and n[2] > 0.05:
                self.surf = 0.08

    def _friction(self, dt):
        s = self.speed()
        if s < 0.1:
            self.vx = self.vy = 0.0
            return
        k = max(0.0, s - max(s, STOP_SPEED) * FRICTION * dt) / s
        self.vx *= k
        self.vy *= k

    def _accelerate(self, wx, wy, target, wspeed, accel, dt):
        add = target - (self.vx * wx + self.vy * wy)
        if add > 0 and (wx or wy):
            a = min(accel * wspeed * dt, add)
            self.vx += a * wx
            self.vy += a * wy

    def _walk(self, dt):
        """Slide along the floor; if blocked, retry from a step higher and keep the better."""
        s = (self.x, self.y, self.z, self.vx, self.vy, self.vz)
        if not self._slide(dt):
            return
        low = (self.x, self.y, self.z, self.vx, self.vy, self.vz)
        h, t = self.hull, self.col.trace
        self.x, self.y, self.z, self.vx, self.vy, self.vz = s
        self.z += STEP * t(self.x, self.y, self.z, self.x, self.y, self.z + STEP, h)[0]
        self._slide(dt)
        f, n, _ = t(self.x, self.y, self.z, self.x, self.y, self.z - STEP, h)
        self.z -= STEP * f
        far = lambda q: (q[0] - s[0]) ** 2 + (q[1] - s[1]) ** 2
        if (n and n[2] < FLOOR_Z) or far(low) >= far((self.x, self.y)):
            self.x, self.y, self.z, self.vx, self.vy, self.vz = low
        else:
            self.vz = 0.0

    def _slide(self, dt):
        """Move, clipping velocity against every face met. True if anything was hit."""
        left, planes, hit = dt, [], False
        ox, oy, oz = self.vx, self.vy, self.vz
        for _ in range(4):
            vx, vy, vz = self.vx, self.vy, self.vz
            if not (vx or vy or vz):
                break
            ex, ey, ez = self.x + vx * left, self.y + vy * left, self.z + vz * left
            f, n, stuck = self.col.trace(self.x, self.y, self.z, ex, ey, ez, self.hull)
            if stuck:
                self.x, self.y, self.z = ex, ey, ez
                break
            if f > 0:
                self.x += (ex - self.x) * f
                self.y += (ey - self.y) * f
                self.z += (ez - self.z) * f
                if f > 0.02:
                    planes = []
            if not n:
                break
            hit = True
            if 0.05 < n[2] < FLOOR_Z:
                self.surf = 0.08
            left -= left * f
            planes.append(n)
            for p in planes:
                cx, cy, cz = self._clip(vx, vy, vz, p)
                if all(cx * q[0] + cy * q[1] + cz * q[2] >= -0.01 for q in planes if q is not p):
                    break
            else:
                if len(planes) != 2:
                    cx = cy = cz = 0.0
                else:                              # run along the crease
                    a, b = planes
                    dx, dy, dz = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
                                  a[0] * b[1] - a[1] * b[0])
                    ln = dx * dx + dy * dy + dz * dz
                    k = (dx * vx + dy * vy + dz * vz) / ln if ln > 1e-6 else 0.0
                    cx, cy, cz = dx * k, dy * k, dz * k
            self.vx, self.vy, self.vz = cx, cy, cz
            if cx * ox + cy * oy + cz * oz <= 0:
                self.vx = self.vy = self.vz = 0.0
                break
        return hit

    @staticmethod
    def _clip(vx, vy, vz, n):
        k = vx * n[0] + vy * n[1] + vz * n[2]
        if k >= 0:
            return vx, vy, vz
        k *= 1.001        # overclip a hair so rounding can't re-hit the same face and eat the move
        return vx - n[0] * k, vy - n[1] * k, vz - n[2] * k


class Block(Brush):
    """Axis-aligned solid, collision only: skips the general face search."""

    def __init__(self, x0, y0, z0, x1, y1, z1):
        self.mins, self.maxs = (float(x0), float(y0), float(z0)), (float(x1), float(y1), float(z1))
        self.pts = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        self.color, self.mat, self.uv, self.solid = (1, 1, 1), 0, {}, True
        self.faces = self.draw = []
        self.hulls = [[(1.0, 0.0, 0.0, x1 + hx), (-1.0, 0.0, 0.0, -x0 + hx), (0.0, 1.0, 0.0, y1 + hy),
                       (0.0, -1.0, 0.0, -y0 + hy), (0.0, 0.0, 1.0, z1 + hz), (0.0, 0.0, -1.0, -z0 + hz)] for hx, hy, hz in HULLS]

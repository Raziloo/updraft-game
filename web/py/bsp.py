"""Loads a Half-Life map file (BSP version 30) that the player supplies: shapes, exact collision hulls, spawns,
teleports, push fields, ladders, water, doors, glass, weapons lying about, its baked light, and the pictures stored
in the file. Pictures that the file only names come from .wad files, if the player opens those too; otherwise such
surfaces are painted with this game's own materials."""
import re
import struct
from array import array
from math import sin, cos, radians, sqrt, atan2, floor, ceil
from physics import Mover, GRAVITY, ACCEL, AIR_ACCEL, AIR_CAP, JUMP_SPEED, MAX_AXIS_SPEED, STAND, DUCK
from world import World, SLAB, PAINT, WOOD, GLOW
from render import Mesh

PLASTER, WATER, OWN, LIT = 9, 32, 50, 200      # materials; LIT is added where the map's own light is used
SHEET = 1024                                 # side of the picture that holds all baked light
EPS = 1 / 32
SOLID = (-2, -6)
UNSEEN = ('sky', 'aaatrigger', 'clip', 'null', 'origin')
# what to paint a surface with, by its name: (part of the name, material, colour). First match wins.
PAINTS = [(k.split(), m, c) for k, m, c in (
    ('water', WATER, (.10, .34, .50)), ('snow', PLASTER, (.90, .92, .95)), ('frostvat', SLAB, (.46, .53, .60)), ('frost ice', SLAB, (.60, .66, .72)),
    ('crete stone rock', SLAB, (.52, .51, .47)), ('crate wood', WOOD, (.60, .42, .24)), ('spotyellow light', GLOW, (1, .80, .35)), ('spotblue laser', GLOW, (.25, .55, 1)),
    ('spotgreen', GLOW, (.3, 1, .4)), ('spotred exit', GLOW, (1, .22, .12)), ('button', PAINT, (.75, .14, .10)), ('glass', PLASTER, (.42, .60, .70)),
    ('poster', PLASTER, (.52, .20, .15)), ('wall14 fifties_w', PLASTER, (.70, .64, .48)), ('fl f01', SLAB, (.42, .40, .36)), ('black', PAINT, (.03, .03, .03)),
    ('drk', PAINT, (.12, .12, .13)), ('fift', PAINT, (.40, .44, .40)), ('babtech metal gar generic', PAINT, (.36, .39, .42)), ('lab', PLASTER, (.62, .66, .68)))]


def picture(data, at):
    """One stored picture: (width, height, colours as RGBA bytes)."""
    name, w, h, first, *_, last = struct.unpack_from('<16s6I', data, at)
    if not 0 < w <= 4096 or not 0 < h <= 4096:
        raise ValueError('damaged picture')
    px, p = data[at + first:at + first + w * h], at + last + w * h // 64 + 2
    pal = data[p:p + 768].ljust(768, b'\0')
    out = bytearray(b'\xff') * (w * h * 4)
    for i in range(3):
        out[i::4] = px.translate(pal[i::3])
    if name[:1] == b'{':
        out[3::4] = px.translate(b'\xff' * 255 + b'\0')
    return w, h, bytes(out)


def shelf(wad):
    """Where each picture of a .wad file is, by name."""
    kind, n, at = struct.unpack_from('<4sII', wad)
    if kind != b'WAD3':
        raise ValueError('not a WAD3 file')
    rows = (struct.unpack_from('<IIIBBH16s', wad, at + 32 * i) for i in range(n))
    return {q[6].split(b'\0')[0].decode('latin1').lower(): q[0] for q in rows if q[3] == 0x43 and not q[4]}


def paint(name):
    for keys, m, c in PAINTS:
        if any(k in name for k in keys):
            return m, c
    return SLAB, (.50, .50, .48)


class BspMover(Mover):
    """Adds what the original engine does with push fields, ladders and water."""
    base = (0.0, 0.0, 0.0)
    view = (0.0, 0.0, 0.0, 0.0)          # yaw, pitch, forward, sideways
    wet = 0

    def step(self, dt, wx, wy, wspeed, jump=False, duck=False):
        self.landed, self.jumped = 0.0, False
        self.surf = max(0.0, self.surf - dt)
        w = self.col.world
        self._duck(duck)
        ladder = w.ladder(self)
        self.wet = w.depth(self)
        if ladder:
            self._climb(dt, ladder, jump)
        elif self.wet > 1:
            self._swim(dt, wspeed, jump)
        else:
            self._ground()
            bx, by, bz = self.base
            if not self.ground:
                self.vz += bz * dt
            if jump and self.ground and (self.auto_hop or not self.jump_held):
                self.vz = JUMP_SPEED + bz * dt
                self.ground, self.jumped = False, True
            g = self.ground
            if g:
                if self.ducked:
                    wspeed *= .333
                self._friction(dt)
                self._accelerate(wx, wy, wspeed, wspeed, ACCEL, dt)
                self.vz = 0.0
            else:
                self.vz -= GRAVITY * dt * .5
                self._accelerate(wx, wy, min(wspeed, AIR_CAP), wspeed, AIR_ACCEL, dt)
            self.vx += bx; self.vy += by
            (self._walk if g else self._slide)(dt)
            self.vx -= bx; self.vy -= by
            if not g:
                self.vz -= GRAVITY * dt * .5
        self.jump_held = jump
        lim = MAX_AXIS_SPEED
        self.vx, self.vy, self.vz = (max(-lim, min(lim, v)) for v in (self.vx, self.vy, self.vz))
        fall, was = -self.vz, self.ground
        if not ladder and self.wet < 2:
            self._ground()
            if self.ground and not was:
                self.landed = max(fall, 1.0)
        self._pushed(dt, w)

    def _pushed(self, dt, w):
        old, p = self.base, w.push(self)
        if p:
            self.base = p
        elif old != (0.0, 0.0, 0.0):                       # leaving a push field: its sideways speed becomes yours
            self.vx += old[0] * (1 + dt * .5)
            self.vy += old[1] * (1 + dt * .5)
            self.base = (0.0, 0.0, 0.0)

    def _wish(self, speed):
        yaw, pitch, f, s = self.view
        c = cos(pitch)
        return [(cos(yaw) * c * f + sin(yaw) * s) * speed, (sin(yaw) * c * f - cos(yaw) * s) * speed, sin(pitch) * f * speed]

    def _climb(self, dt, n, jump):
        self.ground = self.ground and self.vz <= 0
        if jump:
            self.vx, self.vy, self.vz = n[0] * 270, n[1] * 270, 60.0
        else:
            v = self._wish(200.0)
            into = v[0] * n[0] + v[1] * n[1]                # walking at the ladder climbs it
            self.vx, self.vy, self.vz = v[0] - n[0] * into, v[1] - n[1] * into, v[2] - into
            if self.ground and into > 0:
                self.vx += n[0] * 200; self.vy += n[1] * 200
        self.surf = 0.0
        self._slide(dt)

    def _swim(self, dt, wspeed, jump):
        v = self._wish(wspeed * .8)
        if jump:
            v[2] += wspeed * .8
        elif not any(v):
            v[2] -= 60
        k = max(0.0, 1 - 4 * dt)
        self.vx *= k; self.vy *= k; self.vz *= k
        sp = sqrt(sum(c * c for c in v)) or 1.0
        add = sp - (self.vx * v[0] + self.vy * v[1] + self.vz * v[2]) / sp
        if add > 0:
            a = min(ACCEL * sp * dt, add) / sp
            self.vx += v[0] * a; self.vy += v[1] * a; self.vz += v[2] * a
        self.vz += self.base[2] * dt
        self.vx += self.base[0]; self.vy += self.base[1]
        self._walk(dt) if self.ground else self._slide(dt)
        self.vx -= self.base[0]; self.vy -= self.base[1]
        if jump and self.wet == 2 and self.col.trace(self.x, self.y, self.z, self.x + v[0] * .1, self.y + v[1] * .1, self.z, self.hull)[0] < 1:
            self.vz = 225.0                                # hop out over an edge
        self.ground = False


class BspCollider:
    mover = BspMover

    def __init__(self, world, hulls, heads):
        self.world, self.hulls, self.heads = world, hulls, heads
        self.parts = []                                   # solid pieces that are not the world itself
        self.hit = None

    def inside(self, node, x, y, z, hull):
        nodes = self.hulls[hull]
        while node >= 0:
            a, b, c, d, f, k = nodes[node]
            node = f if a * x + b * y + c * z >= d else k
        return node

    def _sweep(self, nodes, node, p1f, p2f, x, y, z, ex, ey, ez):
        """The engine's own recursive test. True while nothing solid was met; the answer is left in self.out."""
        while node >= 0:
            a, b, c, d, f, k = nodes[node]
            t1, t2 = a * x + b * y + c * z - d, a * ex + b * ey + c * ez - d
            if t1 >= 0 and t2 >= 0:
                node = f
            elif t1 < 0 and t2 < 0:
                node = k
            else:
                break
        else:
            if node in SOLID:
                self.start = True
            else:
                self.open = True
            return True
        s = max(0.0, min(1.0, (t1 + EPS if t1 < 0 else t1 - EPS) / (t1 - t2)))
        mf = p1f + (p2f - p1f) * s
        mx, my, mz = x + (ex - x) * s, y + (ey - y) * s, z + (ez - z) * s
        near, far = (k, f) if t1 < 0 else (f, k)
        if not self._sweep(nodes, near, p1f, mf, x, y, z, mx, my, mz):
            return False
        q = far
        while q >= 0:
            pl = nodes[q]
            q = pl[4] if pl[0] * mx + pl[1] * my + pl[2] * mz >= pl[3] else pl[5]
        if q not in SOLID:
            return self._sweep(nodes, far, mf, p2f, mx, my, mz, ex, ey, ez)
        if not self.open:
            return False                                  # never got out of the solid
        if t1 < 0:
            a, b, c, d = -a, -b, -c, -d
        while True:                                       # step back until clear
            q = self.top
            while q >= 0:
                pl = nodes[q]
                q = pl[4] if pl[0] * mx + pl[1] * my + pl[2] * mz >= pl[3] else pl[5]
            if q not in SOLID:
                break
            s -= .1
            if s < 0:
                break
            mf = p1f + (p2f - p1f) * s
            mx, my, mz = x + (ex - x) * s, y + (ey - y) * s, z + (ez - z) * s
        self.out = (max(0.0, mf), (a, b, c, d))
        return False

    def _one(self, head, hull, x, y, z, ex, ey, ez):
        self.top, self.start, self.open, self.out = head, False, False, (1.0, None)
        self._sweep(self.hulls[hull], head, 0.0, 1.0, x, y, z, ex, ey, ez)
        return self.out, self.start and not (self.open and self.out[1])

    def trace(self, sx, sy, sz, ex, ey, ez, hull=STAND):
        (f, n), stuck = self._one(self.heads[0][hull], hull, sx, sy, sz, ex, ey, ez)
        self.hit = None
        for p in self.parts:
            lo, hi = p.reach[hull]
            if p.gone or (sx < lo[0] and ex < lo[0]) or (sx > hi[0] and ex > hi[0]) or (sy < lo[1] and ey < lo[1]) or (sy > hi[1] and ey > hi[1]) or \
                    (sz < lo[2] and ez < lo[2]) or (sz > hi[2] and ez > hi[2]):
                continue
            a, b, c = p.origin
            (g, m), st = self._one(p.heads[hull], hull, sx - a, sy - b, sz - c, ex - a, ey - b, ez - c)
            stuck = stuck or st
            if g < f:
                f, n, self.hit = g, m, p
        return f, n, stuck


class Part:
    """A piece of the map with a job: door, glass, ladder, water, push field, teleport."""
    def __init__(self, ent, lo, hi, heads):
        self.ent, self.kind, self.heads = ent, ent['classname'], heads
        self.home = self.origin = tuple(vec(ent.get('origin')))
        self.swing = self.until = 0.0
        self.span = (0, array('f'))
        self.box = lo, hi
        self.move((0.0, 0.0, 0.0))
        self.gone, self.health = False, float(ent.get('health') or 0)

    def move(self, by):
        self.origin = tuple(a + b for a, b in zip(self.home, by))
        self.lo, self.hi = ([a + o for a, o in zip(q, self.origin)] for q in self.box)
        self.mid = [(a + b) / 2 for a, b in zip(self.lo, self.hi)]
        self.reach = [([a - h for a, h in zip(self.lo, e)], [a + h for a, h in zip(self.hi, e)]) for e in ((17, 17, 37), (17, 17, 19), (1, 1, 1))]

    def near(self, m):
        lo, hi = self.reach[1 if m.ducked else 0]
        return lo[0] < m.x < hi[0] and lo[1] < m.y < hi[1] and lo[2] < m.z < hi[2]


def vec(s):
    return [float(v) for v in (s or '0 0 0').split()]


def aim(ent):
    """Direction from an entity's angles (pitch, yaw, roll; pitch is down)."""
    p, y, _ = (radians(a) for a in vec(ent.get('angles')))
    return cos(p) * cos(y), cos(p) * sin(y), -sin(p)


# the armoury's item numbers
ARMS = dict(enumerate(('mp5', 'tmp', 'p90', 'mac10', 'ak47', 'sg552', 'm4a1', 'aug', 'scout', 'g3sg1', 'awp', 'm3', 'xm1014', 'm249', 'flash', 'he', 'armour', 'helmet', 'smoke')))


class BspWorld(World):
    def __init__(self, data, name='Your map', wads=()):
        super().__init__(name)
        if len(data) < 124 or struct.unpack_from('<i', data)[0] != 30:
            raise ValueError('not a Half-Life map (BSP version 30)')
        self.wads = [(w, shelf(w)) for w in wads]
        lumps = [struct.unpack_from('<ii', data, 4 + 8 * i) for i in range(15)]

        def read(i, f):
            o, n = lumps[i]
            s = struct.Struct(f)
            return list(s.iter_unpack(data[o:o + n // s.size * s.size]))
        text = data[lumps[0][0]:sum(lumps[0])].decode('latin1')
        ents = [dict(re.findall(r'"([^"]*)"\s+"([^"]*)"', x)) for x in re.findall(r'\{(.*?)\}', text, re.S)]
        planes, models = read(1, '<4fi'), read(14, '<9f7i')
        leaves = [q[0] for q in read(10, '<ii6hHH4B')]
        full = [(*planes[p][:4], a if a >= 0 else leaves[~a], b if b >= 0 else leaves[~b]) for p, a, b, *_ in read(5, '<ihh6hHH')]
        clip = [(*planes[p][:4], a, b) for p, a, b in read(9, '<ihh')]
        heads = [(m[10], m[12], m[9]) for m in models]                     # standing, ducked, a point
        self.col = BspCollider(self, (clip, clip, full), heads)
        self.sky = -3100.0
        self.kill_z = models[0][2] + 8
        self.extent = (models[0][:3], models[0][3:6])

        # things with a job
        self.ladders, self.waters, self.pushes, self.ports, self.touch, self.moving = [], [], [], [], [], []
        by_name, own = {}, {}
        for e in ents:
            by_name.setdefault(e.get('targetname'), e)
        for e in ents:
            k = e.get('classname', '')
            if e.get('model', '')[:1] != '*':
                continue
            i = int(e['model'][1:])
            m = models[i]
            p = own[i] = Part(e, m[:3], m[3:6], heads[i])
            if k == 'func_ladder':
                self.ladders.append(p)
            elif k == 'func_water' or k == 'func_illusionary' and e.get('skin') == '-3':
                self.waters.append(p)
            elif k == 'trigger_push':
                sp = float(e.get('speed') or 0)
                self.pushes.append((p, tuple(c * sp for c in aim(e))))
            elif k == 'trigger_teleport' and e.get('target') in by_name:
                to = by_name[e['target']]
                self.ports.append((p, tuple(vec(to.get('origin'))), aim(to)))
            elif k == 'func_buyzone':
                self.buy = p
            elif k in ('func_wall', 'func_door', 'func_door_rotating', 'func_breakable', 'func_pushable', 'func_button'):
                self.col.parts.append(p)
                if k == 'func_button':
                    self.touch.append(p)
                if k in ('func_door', 'func_door_rotating', 'func_breakable'):
                    self.moving.append(p)
        for e in ents:
            k = e.get('classname')
            if k in ('info_player_start', 'info_player_deathmatch'):
                x, y, z = vec(e['origin'])
                self.spawns[int(k == 'info_player_start')].append((x, y, z + 1, vec(e.get('angles'))[1]))
            elif k == 'armoury_entity':
                x, y, z = vec(e['origin'])
                f = self.col.trace(x, y, z + 8, x, y, z - 200, 2)[0]
                self.pickups.append([ARMS.get(int(e.get('item') or 0), 'ammo'), (x, y, z + 8 - 208 * f + 30), 0.0])
        for t in (0, 1):
            if not self.spawns[t]:
                self.spawns[t].extend(self.spawns[1 - t])
        if not self.spawns[0]:
            raise ValueError('no places to start in this map')
        self.posts = [q[1] for q in self.pickups] + [s[:3] for t in self.spawns for s in t]
        self.reset()
        self._skin(data, lumps, read, planes, models, own)

    # --- looks
    def _skin(self, data, lumps, read, planes, models, own):
        points, edges = read(3, '<3f'), read(12, '<HH')
        loop, info, faces = [q[0] for q in read(13, '<i')], read(6, '<8fii'), read(7, '<HHiHH4Bi')
        o = lumps[2][0]
        self.images, self.missing, tex = [], 0, []
        for i in range(struct.unpack_from('<i', data, o)[0]):
            q = struct.unpack_from('<i', data, o + 4 + 4 * i)[0]
            if q < 0:
                tex.append(('', 64, 64, None))
                continue
            name, w, h, at = struct.unpack_from('<16s3I', data, o + q)
            name, own_pic = name.split(b'\0')[0].decode('latin1').lower(), None
            if name not in UNSEEN and name[:1] != '!' and len(self.images) < 100:
                src = (data, o + q) if at else next(((f, at[name]) for f, at in self.wads if name in at), None)
                if src:
                    own_pic = len(self.images)
                    self.images.append(picture(*src))
                else:
                    self.missing += 1
            tex.append((name, w, h, own_pic))
        light, base = memoryview(data), lumps[8][0]
        self.sheet = sheet = bytearray(SHEET * SHEET * 3)
        sheet[:12] = bytes([40]) * 12                      # for faces without light of their own
        sheet[SHEET * 3:SHEET * 3 + 12] = bytes([40]) * 12
        shelf_x, shelf_y, shelf_h = 4, 0, 2
        m, self.outline = Mesh(), []
        for i, md in enumerate(models):
            part = own.get(i)
            if part and (part.kind.startswith('trigger') or part.kind == 'func_buyzone') or i and not part:
                continue
            first, off, seen = len(m.v) // 12, part.origin if part else (0, 0, 0), set()
            for pl, side, e0, n, ti, st, _, _, _, lofs in faces[md[14]:md[14] + md[15]]:
                s0, s1, s2, s3, t0, t1, t2, t3, tx, special = info[ti]
                name, w, h, pic = tex[tx]
                if name in UNSEEN:
                    continue
                k = -1 if side else 1
                nrm = tuple(c * k for c in planes[pl][:3])
                raw = [points[edges[e][0]] if e >= 0 else points[edges[-e][1]] for e in loop[e0:e0 + n]]
                pts = [tuple(c + d for c, d in zip(p, off)) for p in raw]
                if name[:1] == '{' and pic is None:
                    spot = (tuple(sorted((round(p[0]), round(p[1]), round(p[2])) for p in pts)), abs(nrm[0]) > .5)
                    if spot not in seen:
                        seen.add(spot)
                        self._bars(m, name, pts, nrm)
                    continue
                st_ = [(p[0] * s0 + p[1] * s1 + p[2] * s2 + s3, p[0] * t0 + p[1] * t1 + p[2] * t2 + t3) for p in raw]
                if pic is None:
                    mat, col = paint(name)
                    uv = [(0, 0)] * n
                else:
                    mat, col = OWN + pic, (1, 1, 1)
                    u0, v0 = int(st_[0][0] / w), int(st_[0][1] / h)
                    uv = [(a / w - u0, b / h - v0) for a, b in st_]
                if name[:1] == '!':
                    m.poly(pts, nrm, col, mat)
                    continue
                lu = [(1.5 / SHEET, 1 / SHEET)] * n
                if lofs >= 0 and not special & 1:
                    a0, b0 = floor(min(q[0] for q in st_) / 16), floor(min(q[1] for q in st_) / 16)
                    lw, lh = ceil(max(q[0] for q in st_) / 16) - a0 + 1, ceil(max(q[1] for q in st_) / 16) - b0 + 1
                    if lofs + lw * lh * 3 <= lumps[8][1] and lw < SHEET:
                        if shelf_x + lw > SHEET:
                            shelf_x, shelf_y, shelf_h = 0, shelf_y + shelf_h, 0
                        if shelf_y + lh <= SHEET:
                            for r in range(lh):
                                at, to = base + lofs + r * lw * 3, ((shelf_y + r) * SHEET + shelf_x) * 3
                                sheet[to:to + lw * 3] = light[at:at + lw * 3]
                            lu = [((shelf_x + a / 16 - a0 + .5) / SHEET, (shelf_y + b / 16 - b0 + .5) / SHEET) for a, b in st_]
                            shelf_x, shelf_h = shelf_x + lw, max(shelf_h, lh)
                c = float(int(col[0] * 255) * 65536 + int(col[1] * 255) * 256 + int(col[2] * 255))
                for j in range(1, n - 1):
                    for q in (0, j, j + 1):
                        m.v.extend((*pts[q], *nrm, c, *lu[q], *uv[q], mat + LIT))
                if not i and nrm[2] > .25 and pts[0][2] > -1800:
                    self.outline.append([p[:2] for p in pts])
            if part in self.moving:
                part.span = (first, m.v[first * 12:])
        self.verts = m.v

    def _bars(self, m, name, pts, n):
        """Ladders, bars and grates are see-through pictures in the original: here they are real rods."""
        a = 0 if abs(n[0]) > .7 else 1 if abs(n[1]) > .7 else 2
        u, v = [(1, 2), (0, 2), (0, 1)][a]
        lo = [min(p[i] for p in pts) for i in range(3)]
        hi = [max(p[i] for p in pts) for i in range(3)]
        mid = (lo[a] + hi[a]) / 2

        def rod(p, q, r, c=(.30, .31, .32)):
            x, y = [mid] * 3, [mid] * 3
            x[u], x[v], y[u], y[v] = p[0], p[1], q[0], q[1]
            m.tube(x, y, r, r, c, PAINT, 4)
        U0, U1, V0, V1 = lo[u], hi[u], lo[v], hi[v]
        if 'icicle' in name:
            k = int((U1 - U0) / 14)
            for i in range(k):
                x, y = [mid] * 3, [mid] * 3
                x[u] = y[u] = U0 + (i + .5) * 14
                x[v], y[v] = V1, V1 - (V1 - V0) * (.35 + .6 * ((i * 7) % 10) / 10)
                m.tube(x, y, 4, .3, (.80, .90, .97), PAINT, 4)
        elif 'ladder' in name:
            rod((U0 + 2, V0), (U0 + 2, V1), 1.6)
            rod((U1 - 2, V0), (U1 - 2, V1), 1.6)
            for i in range(int((V1 - V0) / 16)):
                rod((U0, V0 + 8 + i * 16), (U1, V0 + 8 + i * 16), 1.2)
        elif 'razor' in name:
            k = max(2, int((U1 - U0) / 12))
            z = lambda i: V0 + (V1 - V0) * (.15 if i % 2 else .85)
            for i in range(k):
                rod((U0 + i * 12, z(i)), (U0 + i * 12 + 12, z(i + 1)), .7, (.55, .56, .58))
        else:
            step = 16 if 'bar' in name else 24
            for i in range(int((U1 - U0) / step) + 1):
                rod((U0 + i * step, V0), (U0 + i * step, V1), 1.3)
            for z in ((V0 + 2, V1 - 2) if 'bar' in name else [V0 + i * step for i in range(int((V1 - V0) / step) + 1)]):
                rod((U0, z), (U1, z), 1.3)

    # --- what the pieces do
    def reset(self):
        """As at the start of a round."""
        for p in self.moving:
            p.health, p.swing, p.until = float(p.ent.get('health') or 0), 0.0, 0.0
            p.gone = False
            p.move((0.0, 0.0, 0.0))

    def look(self, p):
        """Where a moving piece is drawn now: its vertices."""
        v = array('f', p.span[1])
        if p.kind == 'func_breakable':
            return array('f', bytes(len(v) * 4)) if p.gone else v
        if p.kind == 'func_door':
            for i in range(3):
                for j in range(i, len(v), 12):
                    v[j] += p.origin[i] - p.home[i]
            return v
        fl = int(p.ent.get('spawnflags') or 0)
        a = radians(float(p.ent.get('distance') or 90)) * p.swing * (-1 if fl & 2 else 1)
        i, k = (1, 2) if fl & 64 else (2, 0) if fl & 128 else (0, 1)
        c, s, oi, ok = cos(a), sin(a), p.origin[i], p.origin[k]
        for j in range(0, len(v), 12):
            x, y, n, q = v[j + i] - oi, v[j + k] - ok, v[j + 3 + i], v[j + 3 + k]
            v[j + i], v[j + k], v[j + 3 + i], v[j + 3 + k] = oi + x * c - y * s, ok + x * s + y * c, n * c - q * s, n * s + q * c
        return v

    def use(self, game, r):
        """The Use key: works the button or door in front of the rider."""
        o, c = r.eye(), cos(r.pitch)
        d = (cos(r.yaw) * c, sin(r.yaw) * c, sin(r.pitch))
        best = None
        for p in self.touch + [p for p in self.moving if p.kind != 'func_breakable']:
            near = [max(a, min(b, q)) - q for a, b, q in zip(p.lo, p.hi, o)]
            ln = sqrt(sum(q * q for q in near))
            if ln < 80 and (ln < 1 or sum(a * b for a, b in zip(near, d)) > .6 * ln) and (not best or ln < best[0]):
                best = (ln, p)
        if not best:
            return
        p = best[1]
        if p in self.touch:
            self.press(game, p)
        elif not p.ent.get('targetname'):
            self.open(game, p)

    def press(self, game, b):
        for p in self.moving:
            if p.ent.get('targetname') and p.ent.get('targetname') == b.ent.get('target') and not p.until:
                self.open(game, p)

    def open(self, game, p):
        wait = float(p.ent.get('wait') or 3)
        p.until = 0.0 if p.until else 1e9 if wait < 0 else game.t + 1 + wait
        game.emit('door', None, tuple(p.mid))

    def _in(self, p, m):
        o, h = p.origin, 1 if m.ducked else 0
        return p.near(m) and self.col.inside(p.heads[h], m.x - o[0], m.y - o[1], m.z - o[2], h) in SOLID

    def ladder(self, m):
        for p in self.ladders:
            if self._in(p, m):
                a = 0 if p.hi[0] - p.lo[0] < p.hi[1] - p.lo[1] else 1
                s = 1.0 if (m.x, m.y)[a] > p.mid[a] else -1.0
                return (s, 0.0) if a == 0 else (0.0, s)

    def wet(self, x, y, z):
        if self.col.inside(self.col.heads[0][2], x, y, z, 2) == -3:
            return True
        return any(p.lo[0] <= x <= p.hi[0] and p.lo[1] <= y <= p.hi[1] and p.lo[2] <= z <= p.hi[2]
                   and self.col.inside(p.heads[2], x - p.origin[0], y - p.origin[1], z - p.origin[2], 2) != -1 for p in self.waters)

    def depth(self, m):
        h = 18 if m.ducked else 36
        if not self.wet(m.x, m.y, m.z - h + 1):
            return 0
        return 1 if not self.wet(m.x, m.y, m.z) else 3 if self.wet(m.x, m.y, m.z + h * .75) else 2

    def push(self, m):
        out = None
        for p, v in self.pushes:
            if self._in(p, m):
                out = v
        return out

    def run(self, game, r):
        """After each step of a rider: teleports."""
        m = r.m
        for p, to, way in self.ports:
            if self._in(p, m):
                m.ducked = False
                m.place(to[0], to[1], to[2] + 37)
                m.base = (0.0, 0.0, 0.0)
                r.yaw, r.pitch = atan2(way[1], way[0]), 0.0
                game.emit('port', r, p.ent.get('target') or '')
                return

    def tick(self, game, dt):
        """Buttons, and the doors they open."""
        for b in self.touch:
            if int(b.ent.get('spawnflags') or 0) & 256 and any(r.alive and b.near(r.m) for r in game.riders):
                self.press(game, b)
        for p in self.moving:
            if p.kind == 'func_breakable' or not (p.until or p.swing):
                continue
            on = p.until > game.t
            p.swing = max(0.0, min(1.0, p.swing + (dt if on else -dt) * 1.1))
            if p.kind == 'func_door':
                d = aim(p.ent)
                far = sum(abs(d[i]) * (p.hi[i] - p.lo[i]) for i in range(3)) - float(p.ent.get('lip') or 0)
                p.move([c * far * p.swing for c in d])
            else:
                p.gone = p.swing > 0
            if not on:
                p.until = 0.0

    def shot_at(self, at, dmg, part=None):
        """A bullet ended here: glass has only so much patience."""
        for p in self.moving:
            if p.kind == 'func_breakable' and not p.gone and (p is part or part is None and all(p.lo[i] - 3 < at[i] < p.hi[i] + 3 for i in range(3))):
                p.health -= dmg
                if p.health <= 0:
                    p.gone = True
                    return p

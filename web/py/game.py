"""Rules, weapons and bots. No browser code here, so it can be tested headlessly."""
import random
from math import sin, cos, pi, sqrt, atan2, hypot, radians
from physics import Mover, POINT, HULLS, GRAVITY
from arsenal import WEAPONS, NADES, PEN, FIRST, BOTS, GEAR, WARES
from pilot import Pilot, Tour, climb
from world import shot
import world as worlds

TICK = 0.01


NAMES = ['Pim', 'Odalys', 'Bracken', 'Juno', 'Tobiah', 'Wren', 'Marisol', 'Fenn', 'Ishaan', 'Quill', 'Sabine', 'Otto']
TEAMS = ('Embers', 'Tides')
SCORE_LIMIT, ROUND_TIME = 30, 480.0
LAPS, LOAD_TIME = 3, 0.95


def view_dir(yaw, pitch):
    c = cos(pitch)
    return cos(yaw) * c, sin(yaw) * c, sin(pitch)


class Rider:
    def __init__(self, col, name, team, bot=False):
        self.m = getattr(col, 'mover', Mover)(col)
        self.name, self.team, self.bot = name, team, bot
        self.yaw = self.pitch = self.punch = 0.0
        self.kills = self.deaths = 0
        self.cash = 1600
        self.alive, self.hp, self.armour = False, 0, 0
        self.helmet = self.shield = self.up = self.night = False      # up: the shield is held in front
        self.guns, self.cur, self.last = {}, 'knife', 'knife'
        self.sil, self.burst, self.queue = set(), set(), 0             # silencers on, burst switches, shots still to come
        self.rezoom, self.stab, self.blind = 0, False, 0.0
        self.next_fire = self.reload_at = self.respawn_at = self.safe_until = 0.0
        self.trigger = False
        self.flash = -1.0
        self.shot_gap = 9.0
        self.zoomed = 0                 # 0, or which step of the scope
        self.ghost = False
        self.pilot, self.node, self.foe = None, None, None
        self.lost = self.think = self.see_since = self.stall = 0.0
        self.err = (0.0, 0.0)
        self.strafe = 1
        self.load = None                # (tower, fire time, target) while in a cannon
        self.aim_at = 0
        self.gate_at = -9.0
        self.lap, self.stage, self.place_t = 0, 0, None
        self.snap = None
        self.quiet = 0.0
        self.tour = None
        self.remote = False             # played on somebody else's computer
        self.seat = 0                   # keeps bots out of step with each other

    def eye(self):
        m = self.m
        return m.x, m.y, m.z + (12 if m.ducked else 28)

    def give(self, wid, full=True):
        """Take a weapon; without `full` its magazine is all there is."""
        w = WEAPONS[wid]
        if w.slot == 4:
            self.guns[wid] = [min(w.mag, self.guns.get(wid, (0,))[0] + 1), 0]
            return
        if w.slot < 3:
            for k in [k for k in self.guns if WEAPONS[k].slot == w.slot]:
                del self.guns[k]
        if w.slot == 1 or wid == 'elite':
            self.shield = self.up = False
        self.guns[wid] = [w.mag, w.reserve if full else 0]
        self.switch(wid)

    def switch(self, wid):
        if wid in self.guns and wid != self.cur:
            self.last, self.cur = self.cur, wid
            self.up = False
        self.reload_at, self.zoomed, self.rezoom, self.queue = 0.0, 0, 0, 0

    @property
    def w(self):
        return WEAPONS[self.cur]


class Game:
    def __init__(self, world, mode, team=0, bots=7, skill=1, seed=None):
        self.world, self.mode, self.skill = world, mode, skill
        self.own = hasattr(world, 'ports')      # a map file with teleports, doors and water of its own
        if self.own:
            world.reset()
        self.rnd = random.Random(seed)
        self.t = 0.0
        self.events = []
        self.score = [0, 0]
        self.over = None
        self.left = ROUND_TIME
        self.referee = True                     # keeps the score and the clock
        self.pots = []                          # grenades in the air: place, speed, when, whose, kind
        self.smokes = []                        # smoke clouds: place, until
        self.me = Rider(world.col, 'You', team)
        self.riders = [self.me]
        self.run_t = self.run_start = None
        self.ring, self.saved = -1, None
        if mode == 'skirmish':
            names = NAMES[:]
            self.rnd.shuffle(names)
            for i in range(bots):
                self.riders.append(Rider(world.col, names[i % 12], (team + 1 + i) % 2, True))
        elif mode == 'run':
            g = Rider(world.col, 'Pace rider', 1, True)
            g.ghost = True
            self.riders.append(g)
        elif mode == 'laps':
            names = NAMES[:]
            self.rnd.shuffle(names)
            for i in range(bots):
                r = Rider(world.col, names[i % 12], i % 2, True)
                r.quiet = 3 + self.rnd.uniform(0, (2.6, 1.3, .4)[skill]) + i * .25     # reaction at the start
                k = self.rnd.randrange(2)
                r.tour = Tour(world, [('tower', world.loops[k][0]), ('ride', world.loops[k][1])], loop=True)
                self.riders.append(r)
            self.lap_times, self.lap_t = [], 0.0
        for i, r in enumerate(self.riders):
            r.seat = i
            if not r.ghost:
                self.spawn(r, i)

    def emit(self, *e):
        self.events.append(e)

    # --- life cycle
    def spawn(self, r, i=None):
        sp = self.world.spawns[r.team if len(self.world.spawns[r.team]) else 0]
        s = sp[i % len(sp) if i is not None else self.rnd.randrange(len(sp))]
        if r is self.me and self.mode != 'skirmish':
            s = sp[1]
        if self.mode == 'laps':
            s = self.world.grid[(i or 0) % len(self.world.grid)]
        fresh = not r.alive
        r.m.ducked = False
        r.m.place(*s[:3])
        r.yaw, r.pitch, r.zoomed, r.load = radians(s[3]), 0.0, 0, None
        if self.own:
            r.m.base = (0.0, 0.0, 0.0)
            if r.bot and self.rnd.random() < .7:                 # bots cannot surf a map they do not know: they hold its platforms
                x, y, z = self.rnd.choice(self.world.posts)
                r.m.place(x, y, z + 8)
        if fresh:
            r.alive, r.hp, r.armour = True, 100, max(0, r.armour)
            if 'knife' not in r.guns:
                r.give('knife')
            if not any(WEAPONS[k].slot == 2 for k in r.guns):
                r.give(FIRST[r.team])
            for k, a in r.guns.items():
                if WEAPONS[k].slot < 3:
                    a[0], a[1] = WEAPONS[k].mag, WEAPONS[k].reserve
            r.helmet, r.shield, r.up, r.blind, r.rezoom, r.queue = r.helmet and r.armour > 0, False, False, 0.0, 0, 0
            r.safe_until = self.t + 3
        if r.bot and self.mode != 'laps':
            r.tour = None
            ways = self.world.routes[r.team if not r.ghost else 0]
            r.pilot, r.goal = Pilot(self.rnd.choice(ways)) if ways else None, None
            r.lost = 0
            r.node, r.foe, r.stall = None, None, 0.0
            if fresh and self.mode == 'skirmish':
                pick = self.rnd.choice(BOTS[r.team])
                if WEAPONS[pick].price <= r.cash and pick not in r.guns:
                    r.cash -= WEAPONS[pick].price
                    r.give(pick)
                if r.cash > 2500:
                    r.cash -= 1000
                    r.armour, r.helmet = 100, True
        self.emit('spawn', r)

    def restart_run(self):
        self.run_t, self.me.snap, self.ring = None, None, -1
        self.over = None
        self.spawn(self.me)
        for r in self.riders:
            if r.ghost:
                r.alive = False

    def fell(self, r):
        if self.mode in ('run', 'laps') and r.snap:
            m = r.m
            m.place(*r.snap[0], r.snap[1])
            r.yaw = atan2(m.vy, m.vx)
            if r.tour:
                r.tour.ride = None
            self.emit('rewind', r)
        elif r.ghost:
            r.alive = False
        else:
            self.spawn(r)
            self.emit('fell', r)

    # --- shop
    def at_dock(self, r):
        if self.own:
            b = getattr(self.world, 'buy', None)
            return self.mode == 'skirmish' and r.alive and (b and b.near(r.m) or self.t < r.safe_until + 12)
        return self.mode == 'skirmish' and r.alive and r.m.z > getattr(self.world, 'shop_z', 3000) and \
            any((r.m.x - s[0]) ** 2 + (r.m.y - s[1]) ** 2 < 700 ** 2 for s in self.world.spawns[r.team][:1])

    def price(self, r, item):
        """What it costs this rider now."""
        if item in WEAPONS:
            return WEAPONS[item].price
        if item == 'suit' and r.armour >= 100:
            return 350                                    # only the helmet is missing
        if item in ('ammo1', 'ammo2'):
            k = next((k for k in r.guns if WEAPONS[k].slot == int(item[4])), None)
            if not k:
                return 0
            cost, n = WEAPONS[k].clip
            return cost * -(-(WEAPONS[k].reserve - r.guns[k][1]) // n)
        return GEAR[item][1]

    def refuse(self, r, item):
        """Why this rider cannot buy it, or ''."""
        w = WEAPONS.get(item)
        if not self.at_dock(r):
            return 'You can only buy where you start, or in a buy zone'
        if w and w.team not in (None, r.team):
            return 'The other team buys that one'
        if item == 'kit':
            return 'There is no bomb in this game, so no use for a defuse kit'
        if w and (r.guns.get(item, (0,))[0] >= w.mag if w.slot == 4 else item in r.guns) or \
                item == 'vest' and r.armour >= 100 or item == 'suit' and r.armour >= 100 and r.helmet or item == 'night' and r.night or item == 'shield' and r.shield:
            return 'You already carry that'
        if item in ('ammo1', 'ammo2') and not self.price(r, item):
            return 'Your ammunition is full' if any(WEAPONS[k].slot == int(item[4]) for k in r.guns) else 'You have no gun for that'
        if item in ('ammo1', 'ammo2'):
            return '' if r.cash >= min(self.price(r, item), next(WEAPONS[k].clip[0] for k in r.guns if WEAPONS[k].slot == int(item[4]))) else 'Not enough money'
        return '' if r.cash >= self.price(r, item) else 'Not enough money'

    def buy(self, r, item):
        """Returns '' or why not."""
        why = self.refuse(r, item)
        if why:
            return why
        if item in ('ammo1', 'ammo2'):                     # clip by clip, as far as the money goes
            k = next(k for k in r.guns if WEAPONS[k].slot == int(item[4]))
            w, a = WEAPONS[k], r.guns[k]
            while a[1] < w.reserve and r.cash >= w.clip[0]:
                r.cash -= w.clip[0]
                a[1] = min(w.reserve, a[1] + w.clip[1])
        else:
            r.cash -= self.price(r, item)
            if item in ('vest', 'suit'):
                r.armour, r.helmet = 100, item == 'suit' or r.helmet and r.armour > 0
            elif item == 'night':
                r.night = True
            elif item == 'shield':
                for k in [k for k in r.guns if WEAPONS[k].slot == 1 or k == 'elite']:
                    del r.guns[k]
                if not any(WEAPONS[k].slot == 2 for k in r.guns):
                    r.give(FIRST[r.team], False)
                if r.cur not in r.guns:
                    r.switch(next(k for k in r.guns if WEAPONS[k].slot == 2))
                r.shield = True
            else:
                r.give(item, False)
        self.emit('buy', r)
        return ''

    # --- shooting
    def ray_rider(self, o, d, dist, skip):
        """First living rider a ray meets: (distance, rider, headshot)."""
        best = (dist, None, False)
        for r in self.riders:
            if r is skip or not r.alive or r.ghost:
                continue
            m = r.m
            dx, dy, dz = m.x - o[0], m.y - o[1], m.z - o[2]
            along = dx * d[0] + dy * d[1] + dz * d[2]
            if along < -50 or along > best[0] + 50 or dx * dx + dy * dy + dz * dz - along * along > 2500:
                continue
            h = 18 if m.ducked else 36
            t0, t1 = 0.0, best[0]
            for c, di, e in ((dx, d[0], 15), (dy, d[1], 15), (dz, d[2], h)):
                if abs(di) < 1e-6:
                    if abs(c) > e:
                        break
                    continue
                a, b = (c - e) / di, (c + e) / di
                if a > b:
                    a, b = b, a
                t0, t1 = max(t0, a), min(t1, b)
                if t0 > t1:
                    break
            else:
                top = o[2] + d[2] * t0 - m.z
                best = (t0, r, top > h - 15)
        return best

    def alt(self, r):
        """The right mouse button: scope, silencer, burst, stab or shield."""
        w = r.w
        if not r.alive or r.reload_at:
            return
        if r.shield and w.slot > 1:
            if self.t >= r.next_fire:
                r.up, r.next_fire = not r.up, self.t + .4
                self.emit('switch', r, '')
        elif w.zoom:
            r.zoomed, r.rezoom = (r.zoomed + 1) % (len(w.zoom) + 1), 0
            self.emit('switch', r, '')
        elif r.cur == 'knife':
            if self.t >= r.next_fire:
                r.stab = True
                self.fire(r)
        elif w.alt == 'sil' and self.t >= r.next_fire:
            r.sil ^= {r.cur}
            r.next_fire = self.t + 1.6
            self.emit('switch', r, 'Silencer on' if r.cur in r.sil else 'Silencer off')
        elif w.alt == 'burst' and not r.queue:
            r.burst ^= {r.cur}
            self.emit('switch', r, 'Burst fire' if r.cur in r.burst else 'Automatic' if w.auto else 'Single shots')

    def fire(self, r):
        w, m = r.w, r.m
        r.safe_until = 0
        o = r.eye()
        if w.slot == 4:
            self.throw(r, r.cur)
            return
        if r.cur == 'knife':
            stab, r.stab = r.stab, False
            r.next_fire = self.t + (1.1 if stab else w.delay)
            r.flash = self.t
            d = view_dir(r.yaw, r.pitch)
            dist, foe, _ = self.ray_rider(o, d, 74, r)
            wall = self.world.col.trace(*o, *(o[i] + d[i] * 60 for i in range(3)), POINT)[0] < 1
            self.emit('swing', r, bool(foe) or wall)
            if foe:
                back = cos(foe.yaw - r.yaw) > .5
                self.hurt(foe, r, (195 if back else 65) if stab else 40 if back else w.dmg, False)
            return
        ammo = r.guns[r.cur]
        if ammo[0] <= 0:
            self.emit('dry', r)
            r.next_fire = self.t + .25
            self.reload(r)
            return
        ammo[0] -= 1
        gap = self.t - r.flash
        r.shot_gap = min(1.0, r.shot_gap * .55 + gap)
        r.next_fire = self.t + w.delay
        if r.cur in r.burst:                               # three quick shots, then a pause
            r.queue = r.queue - 1 if r.queue else 2
            r.next_fire = self.t + (.06 if r.queue and ammo[0] else .45)
            r.queue = r.queue if ammo[0] else 0
        quiet = r.cur in r.sil
        r.flash = self.t
        r.reload_at = 0.0
        heat = max(0.0, 1 - r.shot_gap * 2.2)
        spread = w.spread * (.4 + 1.5 * heat) + min(m.speed(), 1400) * 9e-6 * (0 if w.pellets > 1 else 1)
        if w.zoom:
            spread = spread * .6 if len(w.zoom) == 1 and r.zoomed else spread if len(w.zoom) == 1 else .0006 + m.speed() * 2e-6 if r.zoomed else w.spread
        if m.ducked:
            spread *= .75
        ends = []
        for _ in range(w.pellets):
            a, q = self.rnd.uniform(0, 2 * pi), spread * sqrt(self.rnd.random())
            d = view_dir(r.yaw + cos(a) * q, r.pitch + r.punch + sin(a) * q)
            far = 9000
            f, n, _ = self.world.col.trace(*o, *(o[i] + d[i] * far for i in range(3)), POINT)
            part = self.world.col.hit if self.own else None
            dist, foe, head = self.ray_rider(o, d, f * far, r)
            p = tuple(o[i] + d[i] * dist for i in range(3))
            ends.append((p, n if not foe else None, bool(foe)))
            if part and not foe:
                self.crack(p, w.dmg, part)
            if foe:
                legs = not head and not foe.m.ducked and p[2] < foe.m.z - 9
                self.hurt(foe, r, w.dmg * (.92 if quiet else 1) * (w.head if head else .75 if legs else 1) * max(.3, w.fall ** (dist / 500)), head)
        r.punch = min(.16, r.punch + radians(w.kick))
        if r.zoomed and w.bolt:                            # the scope comes back when the next round is in
            r.zoomed, r.rezoom = 0, r.zoomed
        self.emit('shot', r, ends)
        if ammo[0] == 0 and ammo[1]:
            self.reload(r)

    def crack(self, at, dmg, part=None):
        p = self.world.shot_at(at, dmg, part)
        if p:
            self.emit('glass', None, tuple(p.mid))

    def reload(self, r):
        a = r.guns.get(r.cur)
        if r.w.slot < 3 and a[0] < r.w.mag and a[1] > 0 and not r.reload_at and not r.up:
            r.reload_at, r.zoomed, r.rezoom, r.queue = self.t + r.w.reload + (.3 if r.w.shells else 0), 0, 0, 0
            self.emit('reload', r)

    def hurt(self, foe, by, dmg, head, how=None):
        if not foe.alive or self.t < foe.safe_until or (by.team == foe.team and by is not foe) or self.over is not None:
            return
        how = how or by.w.name
        if foe.remote:                          # their computer takes the health off
            self.emit('hurt', foe, by, dmg, head)
            self.claim(foe, by, dmg, head, how)
            return
        if foe.up and by is not foe and how in PEN and how != 'HE grenade' and foe.w.slot > 1 and \
                cos(atan2(by.m.y - foe.m.y, by.m.x - foe.m.x) - foe.yaw) > .45:
            self.emit('clang', foe)                       # stopped by the shield
            return
        if foe.armour > 0 and (foe.helmet or not head):
            through = min(1.0, PEN.get(how, 1.0) * .5)
            soak = dmg * (1 - through)
            if soak * .5 > foe.armour:                    # the vest gives out
                soak = foe.armour * 2
            foe.armour = max(0, foe.armour - soak * .5)
            dmg -= soak
        foe.hp -= dmg
        self.emit('hurt', foe, by, dmg, head)
        if foe.hp > 0:
            return
        foe.alive, foe.hp = False, 0
        foe.deaths += 1
        foe.respawn_at = self.t + 3
        foe.armour, foe.helmet = 0, False
        foe.cash = min(16000, foe.cash + 500)
        self.credit(foe, by)
        self.emit('kill', foe, by, how, head)

    def claim(self, foe, by, dmg, head, how):
        """A hit on a remote rider. See netplay."""

    def credit(self, foe, by):
        if by is foe:
            return
        if not by.remote:
            by.kills += 1
            by.cash = min(16000, by.cash + 400)
        if self.referee and self.over is None:
            self.score[by.team] += 1
            if max(self.score) >= SCORE_LIMIT:
                self.over = 0 if self.score[0] > self.score[1] else 1

    def throw(self, r, kind=None):
        """Throw a grenade: the one in hand, or the first one carried."""
        kind = kind or next((k for k in NADES if r.guns.get(k)), None)
        if not kind or not r.guns.get(kind) or self.t < r.next_fire or r.up:
            return
        r.guns[kind][0] -= 1
        if r.guns[kind][0] < 1:
            del r.guns[kind]
            if r.cur == kind:
                r.switch(min((k for k in r.guns if k not in NADES), key=lambda k: WEAPONS[k].slot))
                r.last = 'knife'
        r.next_fire = self.t + .8
        d, o, m = view_dir(r.yaw, r.pitch + .12), r.eye(), r.m
        self.pots.append([list(o), [m.vx + d[0] * 850, m.vy + d[1] * 850, m.vz * .5 + d[2] * 850], self.t + 1.6, r, kind])
        self.emit('throw', r)

    def smoky(self, a, c):
        """Is there a smoke cloud between two points?"""
        for (x, y, z), end in self.smokes:
            if end < self.t:
                continue
            d = [c[i] - a[i] for i in range(3)]
            k = max(0.0, min(1.0, ((x - a[0]) * d[0] + (y - a[1]) * d[1] + (z - a[2]) * d[2]) / (sum(q * q for q in d) or 1)))
            if sum((a[i] + d[i] * k - (x, y, z)[i]) ** 2 for i in range(3)) < 130 ** 2:
                return True
        return False

    def _pots(self, dt):
        for p in self.pots[:]:
            (x, y, z), v = p[0], p[1]
            v[2] -= GRAVITY * .6 * dt
            e = [p[0][i] + v[i] * dt for i in range(3)]
            f, n, _ = self.world.col.trace(x, y, z, *e, POINT)
            p[0] = [p[0][i] + (e[i] - p[0][i]) * f for i in range(3)]
            if n:
                k = 1.45 * (v[0] * n[0] + v[1] * n[1] + v[2] * n[2])
                p[1] = [(v[i] - n[i] * k) * .7 for i in range(3)]
            if self.t > p[2]:
                self.pots.remove(p)
                at, kind = tuple(p[0]), p[4]
                self.emit({'he': 'boom', 'flash': 'bang', 'smoke': 'smoke'}[kind], at)
                if kind == 'smoke':
                    self.smokes = [s for s in self.smokes if s[1] > self.t][-4:] + [((at[0], at[1], at[2] + 45), self.t + 16)]
                    continue
                for r in self.riders:
                    if not r.alive or r.ghost or r.remote:
                        continue
                    o, m = r.eye(), r.m
                    dx, dy, dz = o[0] - at[0], o[1] - at[1], o[2] - at[2]
                    dist = sqrt(dx * dx + dy * dy + dz * dz) + 1
                    if dist > (1500 if kind == 'flash' else 350) or self.world.col.trace(at[0], at[1], at[2] + 2, *o, POINT)[0] < .97:
                        continue
                    if kind == 'flash':
                        d = view_dir(r.yaw, r.pitch)
                        facing = -(dx * d[0] + dy * d[1] + dz * d[2]) / dist
                        r.blind = max(r.blind, self.t + (5.0 if facing > .4 else 1.8) * (1 - dist / 1700))
                        continue
                    k = (1 - dist / 350) * 260 / dist
                    m.vx += dx * k; m.vy += dy * k; m.vz += abs(dz) * k + 60
                    m.ground = False
                    self.hurt(r, p[3], 100 * (1 - dist / 350), False, 'HE grenade')

    # --- one 10 ms tick. `inp`: fwd, side, jump, duck, fire
    def tick(self, inp):
        dt = TICK
        self.t += dt
        if self.mode == 'skirmish' and self.over is None:
            self.left = max(0.0, self.left - dt)
        if self.mode == 'skirmish' and not self.left and self.over is None and self.referee:
            a, b = self.score
            self.over = 2 if a == b else int(b > a)
        for r in self.riders:
            if r.remote:
                continue
            if not r.alive:
                if r.ghost:
                    continue
                if self.t > r.respawn_at and self.over is None:
                    self.spawn(r)
                continue
            r.punch *= .93
            if r.reload_at and self.t >= r.reload_at:
                a, w = r.guns[r.cur], r.w
                n = min(1 if w.shells else w.mag, w.mag - a[0], a[1])
                a[0] += n
                a[1] -= n
                r.reload_at = self.t + w.reload if w.shells and a[0] < w.mag and a[1] else 0.0
                if r.reload_at:
                    self.emit('reload', r)
            if r.rezoom and self.t >= r.next_fire:
                r.zoomed, r.rezoom = r.rezoom, 0
            if r.bot:
                wx, wy, jump, duck, fire = self._bot(r, dt)
            else:
                c, s = cos(r.yaw), sin(r.yaw)
                f, sd = inp['fwd'], inp['side']
                wx, wy = c * f + s * sd, s * f - c * sd
                ln = hypot(wx, wy)
                if ln > 0:
                    wx, wy = wx / ln, wy / ln
                jump, duck, fire = inp['jump'], inp['duck'], inp['fire']
            m = r.m
            if r.load:
                self._loaded(r)
                r.trigger = fire
                continue
            if self.mode == 'laps' and self.t < max(3.0, r.quiet):
                wx = wy = 0.0
                jump = False
            if self.own:
                m.view = (r.yaw, r.pitch, inp['fwd'], inp['side']) if not r.bot else (atan2(wy, wx), 0.0, 1.0 if wx or wy else 0.0, 0.0)
            m.step(dt, wx, wy, r.w.speed * (r.w.slow if r.zoomed else .72 if r.up else 1), jump, duck)
            if m.jumped:
                self.emit('jump', r)
            elif m.landed > 260:
                self.emit('land', r, m.landed)
            for px, py, pz, rad, v in self.world.pads:
                if m.ground and (m.x - px) ** 2 + (m.y - py) ** 2 < rad * rad and abs(m.z - 36 - pz) < 30:
                    m.vx, m.vy, m.vz = v
                    m.ground = False
                    self.emit('pad', r)
            self._machines(r, dt, duck)
            if self.own:
                self.world.run(self, r)
            if fire and r.reload_at and r.w.shells and r.guns[r.cur][0] and not r.trigger:
                r.reload_at = 0.0                              # a shotgun can stop loading to fire
            if r.queue and self.t >= r.next_fire:
                self.fire(r)
            if fire and self.t >= r.next_fire and not r.reload_at and self.over is None and not r.ghost and not (r.up and r.cur != 'knife'):
                if r.w.auto and r.cur not in r.burst or not r.trigger or r.bot:
                    self.fire(r)
            r.trigger = fire
            if m.z < self.world.kill_z:
                self.fell(r)
        self._pots(dt)
        if self.own:
            self.world.tick(self, dt)
        if self.mode == 'skirmish':
            self._pickups()
        if self.mode == 'run':
            self._run()
        elif self.mode == 'laps' and self.t >= 3:
            self.lap_t += dt

    # --- wind towers, cannons, slip hoops
    def _machines(self, r, dt, duck):
        m = r.m
        for t in self.world.towers:
            x, y = m.x - t['x'], m.y - t['y']
            if x * x + y * y > t['r'] ** 2 or not t['z0'] - 10 < m.z < t['z1'] + 60:
                continue
            if m.ground:
                m.vz, m.ground = 300.0, False
                self.emit('lift', r)
                self._lap(r)
            want = 60.0 if duck else t['rise']                     # duck to hover at the gallery
            m.vz += GRAVITY * dt + (want - m.vz) * dt * (7 if duck else 3.5)
            grip = 1.5 if m.vx * m.vx + m.vy * m.vy < 160000 else 25     # catches riders thrown in from outside
            m.vx *= 1 - grip * dt
            m.vy *= 1 - grip * dt
            if m.z > t['z1'] - 20:
                r.load = (t, self.t + LOAD_TIME)
                r.aim_at = r.tour.target if r.tour and r.tour.target is not None else \
                    (self.world.tours and 0) or self.rnd.randrange(2) if r.bot else 0
                m.ducked = False
                m.place(t['x'], t['y'], t['z1'] + 170)
                self._lap(r)                                       # came in through the gallery
                self.emit('load', r)
            return
        if self.t > r.gate_at + 2:
            for c, n, rad, land, secs, label in self.world.gates:
                dx, dy, dz = m.x - c[0], m.y - c[1], m.z - c[2]
                if abs(dx * n[0] + dy * n[1]) < 30 and dx * dx + dy * dy + dz * dz < rad * rad:
                    m.vx, m.vy, m.vz = shot((m.x, m.y, m.z), land, secs)
                    m.ground = False
                    r.gate_at = self.t
                    if r is self.me:
                        r.yaw = atan2(m.vy, m.vx)
                    self.emit('gate', r, label)
        if self.mode == 'laps' and r.stage == 1:
            for c, n, rad, _ in self.world.lap_gates:
                dx, dy = m.x - c[0], m.y - c[1]
                if 0 < dx * n[0] + dy * n[1] < 160 and abs(dx * n[1] - dy * n[0]) < rad + 150 and abs(m.z - c[2]) < 700:
                    r.stage = 2
                    self._snap(r)
                    self.emit('marker', r)

    def _snap(self, r):
        m = r.m
        r.snap = ((m.x, m.y, m.z), (m.vx, m.vy, m.vz))

    def _loaded(self, r):
        t, when = r.load
        m, src = r.m, (t['x'], t['y'], t['z1'] + 170)
        m.place(*src)
        if not r.bot:                                   # aim by looking: nearest target wins
            r.aim_at = min(range(len(t['targets'])), key=lambda i: abs(
                (atan2(t['targets'][i][1][1] - t['y'], t['targets'][i][1][0] - t['x']) - r.yaw + pi) % (2 * pi) - pi))
        label, land, secs = t['targets'][r.aim_at]
        yaw = atan2(land[1] - t['y'], land[0] - t['x'])
        t['yaw'] += ((yaw - t['yaw'] + pi) % (2 * pi) - pi) * .12
        if self.t < when:
            return
        m.vx, m.vy, m.vz = shot(src, land, secs)
        r.load = None
        t['fired'] = self.t
        if r.tour:
            r.tour.fired()
        elif r.bot and r.aim_at < 2 and self.world.loops:
            r.pilot = Pilot(self.world.loops[r.aim_at][1])
        if self.mode == 'laps':
            r.stage = 1
            r.snap = (src, (m.vx, m.vy, m.vz))
        elif self.mode == 'run' and r is self.me and self.run_t is not None:
            r.snap = (src, (m.vx, m.vy, m.vz))
        r.quiet = 0.0
        self.emit('cannon', r, label)

    def _lap(self, r):
        """Entering the tower closes a lap, if the ring marker was passed."""
        if self.mode != 'laps' or r.stage != 2 or r.place_t:
            return
        r.stage, r.lap, r.snap = 0, r.lap + 1, None
        if r is self.me:
            self.lap_times.append(self.lap_t)
            self.emit('lap', r, self.lap_t)
            self.lap_t = 0.0
        if r.lap >= LAPS:
            r.place_t = self.t - 3
            if r is self.me:
                self.over = 4
                self.emit('raced', self.place(), r.place_t)

    def place(self):
        """The player's position in the ring race, from 1."""
        def key(r):
            m = r.m
            T = self.world.towers[0]
            prog = r.lap * 10 + r.stage * 2
            if r.stage == 0:
                prog += (1 if r.load else max(0, m.z - T['z0']) / 8000) - hypot(m.x, m.y) / 1e5
            return (-(1e6 - r.place_t) if r.place_t else 0, -prog)
        return sorted(self.riders, key=key).index(self.me) + 1

    def _pickups(self):
        for p in self.world.pickups:
            if self.t < p[2]:
                continue
            x, y, z = p[1]
            for r in self.riders:
                m = r.m
                if r.alive and not r.remote and abs(m.x - x) < 45 and abs(m.y - y) < 45 and abs(m.z - z) < 60:
                    k = p[0]
                    if k == 'health' and r.hp < 100:
                        r.hp = min(100, r.hp + 40)
                    elif k == 'ammo':
                        for g, a in r.guns.items():
                            a[1] = max(a[1], WEAPONS[g].reserve)
                    elif k in ('armour', 'helmet') and (r.armour < 100 or k == 'helmet' and not r.helmet):
                        r.armour, r.helmet = 100, r.helmet or k == 'helmet'
                    elif k in NADES and r.guns.get(k, (0,))[0] < WEAPONS[k].mag:
                        r.give(k)
                    elif k in WEAPONS and k not in NADES and k not in r.guns and (not r.bot or r.w.slot != 1):
                        r.give(k)
                    else:
                        continue
                    p[2] = self.t + 20
                    self.emit('pickup', r, k, self.world.pickups.index(p))
                    break

    def _run(self):
        m = self.me.m
        if self.run_t is None and m.y > 0 and self.over is None:
            self.run_t = 0.0
            self.emit('go')
            for r in self.riders:
                if r.ghost:
                    self.spawn(r)
                    r.pilot = None
                    r.tour = Tour(self.world, self.world.tours[0 if m.x < 0 else 1])
                    r.m.place(-m.x if abs(m.x) > 30 else 90, m.y, m.z, (m.vx, m.vy, m.vz))
        if self.run_t is None or self.over is not None:
            return
        self.run_t += TICK
        rings = self.world.rings
        for i in range(self.ring + 1, len(rings)):            # a later ring counts, so shortcuts are fair
            c, n, rad, _ = rings[i]
            dx, dy = m.x - c[0], m.y - c[1]
            if 0 < dx * n[0] + dy * n[1] < 200 and abs(dx * n[1] - dy * n[0]) < 560 and abs(m.z - c[2]) < 900:
                self.ring = i
                self._snap(self.me)
                self.emit('ring', i + 1, len(rings))
                break
        fx, fy, fz, fr = self.world.finish
        if m.ground and abs(m.z - 36 - fz) < 40 and hypot(m.x - fx, m.y - fy) < fr + 20:
            self.over = 3
            self.emit('finish', self.run_t)

    def _streets(self, r, dt):
        """Walk the town from place to place; fight on the move, crossing sideways."""
        m, w, rnd = r.m, self.world, self.rnd
        S = w.spots
        near = lambda: min(range(len(S)), key=lambda i: hypot(S[i][0] - m.x, S[i][1] - m.y) + 3 * abs(S[i][2] + 37 - m.z))
        if r.node is None or r.goal is None:
            if r.lost:                                      # the nearest place was walled off: try one in plain sight
                close = sorted(range(len(S)), key=lambda i: hypot(S[i][0] - m.x, S[i][1] - m.y) + 3 * abs(S[i][2] + 37 - m.z))[:9]
                seen = [i for i in close if w.col.trace(m.x, m.y, m.z, S[i][0], S[i][1], S[i][2] + 37, POINT)[0] >= 1]
                r.node = rnd.choice(seen or close)
            else:
                r.node = near()
            r.stall = 0.0
            far = -1 if r.team else 1
            pick = [rnd.randrange(len(S)) for _ in range(4)]
            r.goal = max(pick, key=lambda i: S[i][0] * far) if rnd.random() < .6 else pick[0]
        x, y, _ = S[r.node]
        dx, dy = x - m.x, y - m.y
        ln = hypot(dx, dy) or 1.0
        r.stall += dt
        if ln < 30:
            r.stall, r.lost = 0.0, 0
            if r.node == r.goal:
                r.goal = None
                return (0.0, 0.0), False
            r.node = w.hop[r.goal][r.node]
        elif r.stall > 3.2:
            r.goal, r.lost = None, r.lost + 1
        if r.foe and not r.lost:
            d = hypot(r.foe.m.x - m.x, r.foe.m.y - m.y)
            stop = (self.t * .7 + r.seat * .43) % 2.0 < (.9 if d > 700 else .35)
            if stop:
                return (0.0, 0.0), False
            r.stall -= dt * .5
        return (dx / ln, dy / ln), r.stall > 1.5 and rnd.random() < .03

    def _post(self, r, dt):
        """On a map file: stroll about where you stand, and stay away from edges and holes."""
        m, T = r.m, self.world.col.trace
        r.stall -= dt
        if r.stall <= 0 or r.goal is None:
            r.stall = self.rnd.uniform(.5, 1.6)
            a = self.rnd.uniform(0, 2 * pi)
            r.goal = (cos(a), sin(a)) if self.rnd.random() < .7 else (0.0, 0.0)
        x, y = r.goal
        if (x or y) and m.ground:
            far = 48 + m.speed() * .25
            if T(m.x, m.y, m.z, m.x + x * far, m.y + y * far, m.z, POINT)[0] < 1 or T(m.x + x * far, m.y + y * far, m.z, m.x + x * far, m.y + y * far, m.z - 60, POINT)[0] >= 1:
                r.goal, r.stall = (0.0, 0.0), .15
                s = m.speed()
                return (-m.vx / s, -m.vy / s) if s > 40 else (0.0, 0.0)
        return r.goal

    # --- bots: same movement and weapons as the player, imperfect aim
    def _bot(self, r, dt):
        m, rnd = r.m, self.rnd
        jump = duck = fire = False
        if r.tour:
            wd = r.tour.steer(m, dt) or (0.0, 0.0)
            r.yaw = atan2(m.vy, m.vx) if m.speed() > 60 else r.yaw
            return wd[0], wd[1], False, False, False
        wd = r.pilot.steer(m, dt) if r.pilot else None
        if self.own:
            wd = self._post(r, dt)
        elif hasattr(self.world, 'hop'):
            wd, jump = self._streets(r, dt)
        elif wd is None:
            r.pilot = None
            if r.ghost:
                return 0.0, 0.0, False, False, False
            nodes = self.world.nodes
            if r.node is None:
                r.node = min(range(len(nodes)), key=lambda i: hypot(nodes[i][0] - m.x, nodes[i][1] - m.y))
            nx, ny = nodes[r.node]
            dx, dy = nx - m.x, ny - m.y
            ln = hypot(dx, dy) or 1.0
            r.stall += dt
            r.quiet += dt
            if ln < 60 or r.stall > 4:
                r.node = (r.node + rnd.choice((1, -1, 1, 2))) % len(nodes)
                r.stall = 0.0
            t = self.world.towers[0]
            if hypot(m.x - t['x'], m.y - t['y']) < t['r'] and m.z > t['z0'] + 60 or r.quiet > 14 and not r.foe:
                wd = climb(t, m)                                    # take the wind up and go round again
                if r.quiet > 40:
                    r.quiet = 0.0
            elif m.speed() > 330 and m.ground:         # brake before the edge
                s = m.speed()
                wd = (-m.vx / s, -m.vy / s)
            elif r.foe and hypot(m.x, m.y) < 1150:
                a = atan2(r.foe.m.y - m.y, r.foe.m.x - m.x) + pi / 2
                wd = (cos(a) * r.strafe, sin(a) * r.strafe)
                jump = rnd.random() < .004
            else:
                wd = (dx / ln, dy / ln)
        elif r.ghost:
            r.yaw = atan2(m.vy, m.vx)
            return wd[0], wd[1], False, False, False
        r.think -= dt
        if r.think <= 0:
            r.think = .22 + rnd.random() * .1
            if rnd.random() < .25:
                r.strafe = -r.strafe
            old, r.foe = r.foe, None
            o, best = r.eye(), 3600.0
            cand = sorted((hypot(e.m.x - m.x, e.m.y - m.y) + abs(e.m.z - m.z), i) for i, e in enumerate(self.riders)
                          if e.alive and e.team != r.team and self.t > e.safe_until)
            for d, i in cand[:3]:
                e = self.riders[i]
                if d < best and self.world.col.trace(*o, *e.eye(), POINT)[0] >= 1 and not (self.smokes and self.smoky(o, e.eye())):
                    r.foe = e
                    break
            if r.blind > self.t:
                r.foe = None
            if r.foe is not old:
                r.see_since = self.t
            k = (.075, .045, .022)[self.skill]
            r.err = (rnd.gauss(0, k), rnd.gauss(0, k * .6))
            if r.cur != 'knife' and r.guns[r.cur][0] == 0:
                self.reload(r)
            if r.cur != 'knife' and r.guns[r.cur] == [0, 0]:
                r.switch(next((g for g, a in r.guns.items() if a[0] + a[1] and WEAPONS[g].slot < 3), 'knife'))
        if r.foe and r.foe.alive:
            o, e = r.eye(), r.foe.m
            dx, dy, dz = e.x - o[0], e.y - o[1], e.z + 10 - o[2]
            ty, tp = atan2(dy, dx) + r.err[0], atan2(dz, hypot(dx, dy)) + r.err[1]
            ok = self.t - r.see_since > (.7, .45, .25)[self.skill]
        else:
            ty, tp, ok = (atan2(m.vy, m.vx) if m.speed() > 40 else r.yaw), 0.0, False
        turn = (ty - r.yaw + pi) % (2 * pi) - pi
        step = (5, 8, 13)[self.skill] * dt
        r.yaw += max(-step, min(step, turn))
        r.pitch += max(-step, min(step, tp - r.pitch))
        if ok and abs(turn) < .06:
            w = r.w
            slow = 2.6 if w.bolt else .8 if len(w.zoom) > 1 else 1.2 if w.pellets > 1 else .34 if w.slot == 2 else 0
            fire = self.t - r.flash > slow and (slow or (self.t * 1.3 + r.seat % 7) % 1 < .5)
            if len(w.zoom) > 1:
                r.zoomed = int(fire)
        return wd[0], wd[1], jump, duck, fire

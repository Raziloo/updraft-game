"""Rooms: several computers playing one match. No browser code here, so it can be tested headlessly.

Every player's computer runs that player and sends about 20 states a second to everybody. A state is complete
in itself, so a lost one does no harm. Things that happen once (shots, hits, takedowns) ride along in the next
few states, numbered, and each is acted on once.
Whoever shoots decides whether it hit. Whoever is hit takes the health off. One player, the host, also runs the
bots, clock and score; if the host leaves or hides the page, somebody else takes over from the last state.

`link` carries the states: link.me, link.send(text), link.poll() -> [(player id, state or None), ...]
"""
import json
import random
from math import pi, isfinite
from arsenal import WEAPONS, NADES, FIRST
from game import Game, Rider, NAMES, ROUND_TIME

RATE, LAG = .05, .1                      # seconds between states; how far in the past others are drawn
LIMIT = 3600                             # bytes per state (the hosted page allows 4096)
QUIET, STALE = 1.5, 5.0                  # seconds without a host before a new one steps up; until a player counts as gone
GUNS = list(WEAPONS)
MAPS = {'town': 'Saffron Wells', 'skirmish': 'Cloud Harbour', 'chalk': 'Chalk Sound', 'file': 'Map file'}
LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ'       # no I, L or O: they get misread
MOST = 12                                # riders in a match, bots included


def new_code():
    return ''.join(random.SystemRandom().choice(LETTERS) for _ in range(5))


def clean_code(s):
    return ''.join(c for c in str(s).upper() if c in LETTERS)[:5]


def clean_name(s):
    return ' '.join(''.join(c for c in str(s) if c.isprintable()).split())[:14] or 'Player'


def num(v, lo, hi):
    v = float(v)
    if not isfinite(v):
        raise ValueError(v)
    return max(lo, min(hi, v))


def pack(r, t):
    m = r.m
    f = r.alive | m.ducked << 1 | bool(m.ground) << 2 | (m.surf > 0) << 3 | bool(r.reload_at) << 4 | (t < r.safe_until) << 5 | r.shield << 6 | r.up << 7 | (r.cur in r.sil) << 8
    return [round(m.x, 1), round(m.y, 1), round(m.z, 1), round(r.yaw % (2 * pi), 3), round(r.pitch, 3),
            int(m.vx), int(m.vy), int(m.vz), int(f), GUNS.index(r.cur), int(r.hp + .99), int(r.armour), r.kills, r.deaths]


def unpack(a):
    """Checks everything: it came from another computer."""
    return [num(v, -60000, 60000) for v in a[:3]] + [num(a[3], -7, 7), num(a[4], -1.6, 1.6)] + \
        [num(v, -9000, 9000) for v in a[5:8]] + [int(num(a[8], 0, 511)), int(num(a[9], 0, len(GUNS) - 1))] + \
        [int(num(v, 0, 9999)) for v in a[10:14]]


class Peer:
    """Another player, as last heard."""
    def __init__(self, pid):
        self.id, self.s, self.heard, self.seq, self.shift = pid, {}, 0.0, None, None

    @property
    def term(self):
        return 0 if self.s.get('away') else self.s.get('host', 0)


class Room:
    def __init__(self, link, name, team, create=False, now=0.0):
        self.link, self.name, self.team = link, clean_name(name), team
        self.peers = {}
        self.term = int(create)                       # above 0: this computer is the host
        self.top = self.term                          # highest term seen
        self.set = dict(map='town', bots=4, skill=1, match=0)
        self.live = None                              # the host's running match: [clock, score, score, over, bots]
        self.away = False
        self.found = create                           # a host has been seen, so the room exists
        self.since = now                              # when there last was a host
        self.sent, self.seq, self.out = -9.0, 0, []
        self.game = None
        self.entered = 0

    # --- who is here
    @property
    def hosting(self):
        return self.term > 0

    def here(self, now):
        return [p for p in self.peers.values() if p.s and not p.s.get('away') and now - p.heard < STALE]

    def roster(self, now):
        rows = [(self.link.me, self.name, self.team, self.hosting, True)]
        rows += [(p.id, p.s['name'], p.s['team'], p.term > 0 and not self.hosting, False) for p in self.here(now)]
        return sorted(rows, key=lambda r: (r[2], r[0]))

    def missing(self, now):
        """True once it is clear that nobody has a room with this code."""
        return not self.found and now - self.since > 5

    # --- host's controls
    def start(self):
        if self.hosting:
            self.set['match'] = random.randrange(1, 1 << 30)
            self.live = None

    def change(self, k, v):
        if self.hosting:
            self.set[k] = v

    def to_enter(self):
        """The number of a match that has begun and that this player is not in yet."""
        m = self.set['match']
        if m and m != self.entered and (self.hosting or self.live and self.live[3] is None):
            return m

    def enter(self, world):
        self.entered = self.set['match']
        self.game = NetGame(world, self)
        return self.game

    def hide(self, away, now):
        """The page went out of sight (browsers stop it there) or came back."""
        self.away = away
        if away:
            self.term = 0                             # `follow` hands the bots over on the next frame
        else:
            self.since = now
            for p in self.peers.values():
                p.seq = None                          # old news
        self.send(now)

    # --- states in and out
    def happened(self, now, keep, *e):
        self.seq += 1
        self.out.append((now + keep, [self.seq, *e]))

    def state(self, now):
        s = dict(name=self.name, team=self.team, host=self.term, t=int(now * 1000), match=self.entered if self.game else 0)
        if self.away:
            s['away'] = 1
        if self.hosting:
            s['set'] = self.set
        g = self.game
        if g:
            s['me'] = pack(g.me, g.t)
            if self.hosting:
                s['live'] = [int(g.left * 1000), *g.score, g.over, [[r.num, r.team] + pack(r, g.t) for r in g.bots]]
            self.out = [q for q in self.out if q[0] > now]
            s['ev'] = [e for _, e in self.out]
        return s

    def send(self, now):
        self.sent = now
        s = self.state(now)
        dump = lambda: json.dumps(s, separators=(',', ':'))
        text = dump()
        while len(text) > LIMIT and s.get('ev'):      # sights and sounds can go, hits cannot
            i = next((i for i, e in enumerate(s['ev']) if e[1] in 'sw'), 0)
            del s['ev'][i]
            text = dump()
        self.link.send(text)

    def tick(self, now):
        for pid, s in self.link.poll():
            if s is None:
                self.peers.pop(pid, None)
                continue
            p = self.peers.setdefault(pid, Peer(pid))
            try:
                self.hear(p, s, now)
            except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
                continue                              # garbled or from another version: ignore it
        self.elect(now)
        if self.game:
            self.game.follow(now)
        if now - self.sent >= (RATE if self.game else .4):
            self.send(now)

    def hear(self, p, s, now):
        clean = dict(name=clean_name(s['name']), team=int(num(s['team'], 0, 1)), host=int(num(s['host'], 0, 1 << 30)),
                     t=num(s['t'], 0, 1e13) / 1000, match=int(num(s['match'], 0, 1 << 30)), away=bool(s.get('away')))
        if 'me' in s:
            clean['me'] = unpack(s['me'])
        if clean['host']:
            q = s['set']
            clean['set'] = dict(map=q['map'] if q['map'] in MAPS else 'town', bots=int(num(q['bots'], 0, MOST - 1)),
                                skill=int(num(q['skill'], 0, 2)), match=int(num(q['match'], 0, 1 << 30)))
            if clean['set']['map'] == 'file':             # everybody needs the same file: which one
                clean['set'].update(key=''.join(c for c in str(q['key']) if c in '0123456789abcdef')[:16], title=clean_name(q['title']))
            if 'live' in s:
                c, a, b, over, bots = s['live']
                clean['live'] = [num(c, 0, ROUND_TIME * 1000) / 1000, int(num(a, 0, 999)), int(num(b, 0, 999)),
                                 None if over is None else int(num(over, 0, 2)),
                                 [(int(num(q[0], 0, 11)), int(num(q[1], 0, 1)), unpack(q[2:])) for q in bots[:MOST]]]
        # clocks differ: remember the quickest arrival, and let it creep so that drift cannot build up
        lag = now - clean['t']
        p.shift = lag if p.shift is None or abs(lag - p.shift) > 2 else min(lag, p.shift + .0005)
        p.s, p.heard = clean, now
        ev = [e for e in s.get('ev', ()) if type(e) is list and len(e) > 1 and type(e[0]) is int]
        last = max((e[0] for e in ev), default=p.seq or 0)
        if p.seq is not None and self.game and clean['match'] == self.entered and not self.away:
            for e in ev:
                if e[0] > p.seq:
                    self.game.told(p, e[1:])
        p.seq = max(p.seq or 0, last)

    def elect(self, now):
        here = self.here(now)
        top = max((p for p in here if p.term), key=lambda p: (p.term, p.id), default=None)
        if top:
            self.top = max(self.top, top.term)
            if self.term and (top.term, top.id) > (self.term, self.link.me):
                self.term = 0
        if self.term:
            self.since = now
        elif top:
            if not self.found:                        # just arrived: go where a player is wanted
                n = [sum(p.s['team'] == t for p in here) for t in (0, 1)]
                self.team = self.team if n[0] == n[1] else int(n[1] < n[0])
            self.found, self.since = True, now
            self.set = dict(top.s['set'])
            self.live = top.s.get('live')
        elif self.found and not self.away and now - self.since > QUIET:
            # the host is gone: first choice is somebody who is in the match
            rank = [(p.s['match'] != self.set['match'], p.id) for p in here]
            if all((self.entered != self.set['match'], self.link.me) < q for q in rank):
                self.term = self.top = self.top + 1
                self.since = now
                if not self.live or self.live[3] is not None:
                    self.set['match'] = self.entered  # that match had ended: wait in the room
        self.boss = top if not self.term else None


class NetGame(Game):
    def __init__(self, world, room):
        self.room, self.bots = None, []
        super().__init__(world, 'skirmish', room.team, 0, room.set['skill'])
        self.me.name, self.me.rid = room.name, room.link.me
        self.by_id = {self.me.rid: self.me}
        self.room, self.match = room, room.entered
        self.referee = room.hosting
        self.now = 0.0
        self.spawn(self.me)
        if self.referee:
            here = [p for p in room.peers.values() if p.s and not p.s.get('away')]
            sides = [1 - room.team, room.team]        # riders on each team so far
            for p in here:
                sides[p.s['team']] += 1
            for i in range(min(room.set['bots'], max(0, MOST - 1 - len(here)))):
                team = int(sides[1] < sides[0])
                sides[team] += 1
                self.spawn(self.bot(i, team))
        self.events.clear()

    def bot(self, i, team):
        r = Rider(self.world.col, NAMES[i], team, True)
        r.num, r.rid, r.seat, r.snaps = i, 'b%d' % i, i + 1, []
        r.remote = not self.referee
        self.bots.append(r)
        self.riders.append(r)
        self.by_id[r.rid] = r
        return r

    # --- telling the others
    def emit(self, *e):
        self.events.append(e)
        if not self.room or len(e) < 2 or getattr(e[1], 'remote', True):
            return
        k, r, say = e[0], e[1], lambda keep, *q: self.room.happened(self.now, keep, *q)
        if k == 'shot':
            step = max(1, len(e[2]) // 3)
            say(.45, 's', r.rid, *([int(c) for c in p] + [int(flesh)] for p, n, flesh in e[2][::step][:3]))
        elif k == 'swing':
            say(.45, 'w', r.rid, int(e[2]))
        elif k == 'kill':
            say(2.5, 'k', r.rid, e[2].rid, e[3], int(e[4]))
        elif k == 'throw':
            say(1.2, 't', r.rid, [round(c, 1) for c in self.pots[-1][0] + self.pots[-1][1]], NADES.index(self.pots[-1][4]))
        elif k == 'pickup':
            say(2.5, 'p', e[3])
        elif k == 'cannon':
            say(1, 'c', r.rid)

    def claim(self, foe, by, dmg, head, how):
        self.room.happened(self.now, 2.5, 'h', foe.rid, by.rid, round(dmg, 1), int(head), how)

    # --- hearing from the others
    def told(self, p, e):
        """One event from player `p`, who may only speak for their own rider, or as host for the bots."""
        k = e[0]
        own = lambda rid: rid == p.id or p.term > 0 and str(rid)[:1] == 'b'
        r = self.by_id.get(e[1]) if k != 'p' else None
        if k == 'p':
            self.world.pickups[int(num(e[1], 0, len(self.world.pickups) - 1))][2] = self.t + 20
        elif k == 'h':
            by = self.by_id.get(e[2])
            if r and by and not r.remote and own(e[2]):
                self.hurt(r, by, num(e[3], 0, 500), bool(e[4]), str(e[5])[:16])
        elif not r or not r.remote or not own(e[1]):
            return
        elif k == 's':
            r.flash = self.t
            o, ends = r.eye(), []
            for q in e[2:5]:
                at = tuple(num(c, -60000, 60000) for c in q[:3])
                d = [o[i] - at[i] for i in range(3)]
                ln = sum(c * c for c in d) ** .5 or 1
                ends.append((at, None if q[3] else tuple(c / ln for c in d), bool(q[3])))
            self.events.append(('shot', r, ends))
            if self.own:
                for at, n, _ in ends:
                    if n:
                        self.crack(at, r.w.dmg)
        elif k == 'w':
            r.flash = self.t
            self.events.append(('swing', r, bool(e[2])))
        elif k == 'k':
            by = self.by_id.get(e[2])
            if by:
                self.credit(r, by)
                r.alive = False
                r.snaps.clear()
                self.events.append(('kill', r, by, str(e[3])[:16], bool(e[4])))
        elif k == 't':
            v = [num(c, -60000, 60000) for c in e[2]]
            self.pots = self.pots[-30:] + [[v[:3], v[3:6], self.t + 1.6, r, NADES[int(num(e[3], 0, 2))]]]
            self.events.append(('throw', r))
        elif k == 'c' and self.world.towers:
            self.world.towers[0]['fired'] = self.t
            self.events.append(('cannon', r, ''))

    def follow(self, now):
        """Once a frame: who is in the match, where they are, and what the host says."""
        self.now, room = now, self.room
        was, self.referee = self.referee, room.hosting
        if self.referee != was:                       # the bots change hands
            for r in self.bots:
                r.remote = not self.referee
                r.snaps.clear()
                if self.referee:
                    r.node = r.foe = r.goal = r.load = None
                    r.pilot, r.stall, r.lost, r.respawn_at = None, 0.0, 0, self.t + 3
                    held, r.guns = r.cur, {}
                    for k in ('knife', FIRST[r.team], held):
                        if k not in r.guns:
                            r.give(k)
                    r.switch(held)
        players = {p.id: p for p in room.here(now) if p.s['match'] == self.match and 'me' in p.s}
        for r in self.riders[1:]:
            if not r.bot and r.rid not in players:
                self.riders.remove(r)
                del self.by_id[r.rid]
        for p in players.values():
            r = self.by_id.get(p.id)
            if not r:
                r = Rider(self.world.col, p.s['name'], p.s['team'])
                r.rid, r.remote, r.snaps = p.id, True, []
                self.riders.append(r)
                self.by_id[p.id] = r
            r.name, r.team = p.s['name'], p.s['team']
            self.move(r, p, p.s['me'], now)
        b = room.boss
        if b and not self.referee and b.s.get('live') and b.s['match'] == self.match:
            self.left, self.score[0], self.score[1], over, bots = b.s['live']
            if self.over is None:
                self.over = over
            for i, team, a in bots:
                r = self.by_id.get('b%d' % i) or self.bot(i, team)
                r.team = team
                self.move(r, b, a, now)

    def move(self, r, p, a, now):
        """Slide a remote rider along its last states, a moment in the past, so that it moves smoothly."""
        q, t = r.snaps, p.s['t']
        if not q or t > q[-1][0]:
            q.append((t, a))
            if len(q) > 1 and sum(abs(a[i] - q[-2][1][i]) for i in range(3)) > 400:
                del q[:-1]                            # respawned: jump, do not slide
            if a[8] & 1 and not r.alive:
                del q[:-1]
        at = now - p.shift - LAG
        while len(q) > 2 and q[1][0] <= at:
            del q[0]
        A, B = q[0], q[-1] if len(q) < 2 else q[1]
        k = max(0.0, min(1.0, (at - A[0]) / (B[0] - A[0]))) if B[0] > A[0] else 1.0
        A, B, m = A[1], B[1], r.m
        m.x, m.y, m.z, _, r.pitch, m.vx, m.vy, m.vz = (A[i] + (B[i] - A[i]) * k for i in range(8))
        r.yaw = A[3] + ((B[3] - A[3] + pi) % (2 * pi) - pi) * k
        f = B[8]
        m.ducked, m.ground, m.surf = bool(f & 2), bool(f & 4), float(f >> 3 & 1)
        r.reload_at = self.t + 1 if f & 16 else 0.0
        r.safe_until = self.t + .2 if a[8] & 32 else 0.0
        r.alive, r.cur, r.hp, r.armour, r.kills, r.deaths = bool(a[8] & 1), GUNS[B[9]], *a[10:14]
        r.shield, r.up = bool(f & 64), bool(f & 128)
        r.sil = {r.cur} if f & 256 else set()

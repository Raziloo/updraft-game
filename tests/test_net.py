"""Rooms without a browser: several copies of the game on a line that delays and drops states.
Usage: test_net.py [match|handover|rules]"""
import sys, os, random, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'web', 'py'))
import netplay, town
from netplay import *
from math import hypot


class Air:
    """A bad network: every state takes 20 to 120 ms and one in ten is lost."""
    def __init__(self, seed=1, drop=.1):
        self.rnd, self.now, self.box, self.drop, self.biggest = random.Random(seed), 0.0, {}, drop, 0

    def plug(self, me):
        air = self

        class Link:
            def __init__(self):
                self.me = me
                air.box[me] = []

            def send(self, text):
                air.biggest = max(air.biggest, len(text))
                for k, q in air.box.items():
                    if k != me and air.rnd.random() > air.drop:
                        q.append((air.now + air.rnd.uniform(.02, .12), me, json.loads(text)))

            def poll(self):
                q = air.box[me]
                due = {m: s for t, m, s in sorted(q, key=lambda v: v[0]) if t <= air.now}     # newest only, like the real ones
                air.box[me] = [v for v in q if v[0] > air.now]
                return list(due.items())
        return Link()

    def unplug(self, me):
        del self.box[me]
        for q in self.box.values():
            q.append((self.now + .13, me, None))       # after its last states, as on a real line


class Seat:
    """One computer: a room, a game, and a player driven like a bot. Its clock is off by some seconds."""
    def __init__(self, air, me, name, team, create=False):
        self.air, self.skew = air, 100 * len(air.box)
        self.world, self.game, self.on = town.saffron_wells(), None, True
        self.room = Room(air.plug(me), name, team, create, self.now())
        self.seen, self.hops = {}, 0

    def now(self):
        return self.air.now + self.skew

    def frame(self):
        self.room.tick(self.now())
        if self.room.to_enter():
            self.game = self.room.enter(self.world)
            self.game.me.bot = True
        g = self.game
        if g:
            for _ in range(2):
                g.tick(None)
            for e in g.events:
                self.seen[e[0]] = self.seen.get(e[0], 0) + 1
            g.events.clear()


def play(air, seats, secs):
    for _ in range(int(secs * 50)):
        air.now += .02
        for s in seats:
            s.frame()


def match():
    air = Air()
    a, b = Seat(air, 'aa', 'Ana', 0, True), Seat(air, 'bb', 'Ben', 1)
    play(air, (a, b), 1)
    assert len(a.room.roster(a.now())) == len(b.room.roster(b.now())) == 2 and a.room.hosting and not b.room.hosting
    a.room.change('bots', 4)
    a.room.start()
    play(air, (a, b), 20)
    c = Seat(air, 'cc', 'Cy', 1)                      # a late friend goes straight in
    play(air, (a, b, c), 60)
    gs = [s.game for s in (a, b, c)]
    print('scores', [g.score for g in gs], 'clocks', ['%.1f' % g.left for g in gs], 'riders', [len(g.riders) for g in gs], 'largest state', air.biggest)
    print('events on each', [s.seen for s in (a, b, c)])
    assert all(len(g.riders) == 7 for g in gs) and air.biggest <= LIMIT
    assert sum(gs[0].score) > 3 and max(g.left for g in gs) - min(g.left for g in gs) < .5
    for g in gs[1:]:
        assert all(abs(x - y) <= 1 for x, y in zip(g.score, gs[0].score))
    # everybody sees everybody near where they are (drawn a moment late, and they run at 250 units a second)
    for i, s in enumerate((a, b, c)):
        for t in (a, b, c):
            me, r = t.game.me, s.game.by_id[t.room.link.me]
            if s is not t and me.alive and r.alive:
                assert hypot(me.m.x - r.m.x, me.m.y - r.m.y) < 140, (s.room.name, r.name, me.m.x - r.m.x, me.m.y - r.m.y)
            assert abs(r.kills - me.kills) <= 1 and abs(r.deaths - me.deaths) <= 1 and r.name == t.room.name
    assert sum(r.kills for r in gs[0].riders) >= sum(gs[0].score) - 2
    gs[0].left = .01                                  # the clock runs out for everybody
    play(air, (a, b, c), 1)
    assert gs[0].over is not None and all(g.over == gs[0].over for g in gs)
    a.room.start()
    play(air, (a, b, c), 2)
    assert all(s.game.score is not g.score and s.game.over is None for s, g in zip((a, b, c), gs)) and len({s.game.match for s in (a, b, c)}) == 1


def handover():
    air = Air(3)
    a, b, c = Seat(air, 'aa', 'Ana', 0, True), Seat(air, 'bb', 'Ben', 1), Seat(air, 'cc', 'Cy', 0)
    play(air, (a, b, c), 1)
    a.room.start()
    play(air, (a, b, c), 15)
    score, left = b.game.score[:], b.game.left
    air.unplug('aa')                                  # the host's computer goes away
    play(air, (b, c), 6)
    assert all(not r.remote and r.cur in r.guns for r in b.game.bots) and all(r.remote for r in c.game.bots), \
        (b.room.term, c.room.term, [(r.remote, r.cur, list(r.guns)) for r in b.game.bots])
    play(air, (b, c), 19)
    assert b.room.hosting and not c.room.hosting, 'one new host'
    print('after the host left:', score, '->', b.game.score, c.game.score, 'clock %.1f -> %.1f' % (left, b.game.left))
    assert len(b.game.riders) == len(c.game.riders) == 6 and sum(b.game.score) > sum(score) and b.game.left < left - 15
    assert all(abs(x - y) <= 1 for x, y in zip(b.game.score, c.game.score))
    b.room.hide(True, b.now())                        # the new host switches to another tab
    play(air, (c,), 8)                                # long enough even if the goodbye got lost
    assert c.room.hosting and 'bb' not in c.game.by_id
    b.room.hide(False, b.now())                       # and comes back, no longer host
    play(air, (b, c), 4)
    assert c.room.hosting and not b.room.hosting and 'bb' in c.game.by_id
    assert all(r.remote for r in b.game.bots) and all(not r.remote for r in c.game.bots), 'one computer runs the bots'
    lost = Room(Air().plug('zz'), 'Zed', 0, False, 0)
    lost.tick(6)
    assert lost.missing(6) and not lost.hosting, 'a wrong code makes no room'


def rules():
    """Garbage and cheating messages do nothing."""
    air = Air(5, 0)
    a, b = Seat(air, 'aa', 'Ana', 0, True), Seat(air, 'bb', '<b>Ben</b> has a long name', 1)
    a.room.change('bots', 0)
    play(air, (a, b), 1)
    a.room.start()
    play(air, (a, b), 4)
    assert [r[1] for r in a.room.roster(a.now())] == ['Ana', '<b>Ben</b> has'[:14]] and len(a.game.riders) == 2
    for bad in (1, 'x', [], {}, {'name': 'x'}, {'name': 1, 'team': 'a', 'host': 0, 't': 0, 'match': 0},
                {'name': 'E', 'team': 0, 'host': 0, 't': 1, 'match': 0, 'me': [1e999] * 14},
                {'name': 'E', 'team': 0, 'host': 9, 't': 1, 'match': 0, 'set': {}}):
        air.box['aa'].append((0, 'evil', bad))
        a.frame()
    assert a.room.hosting and len(a.game.riders) == 2
    hp = a.game.me.hp
    p = a.room.peers['bb']
    a.game.me.safe_until = 0
    for e in (['h', 'aa', 'aa', 500, 1, 'x'], ['s', 'aa'], ['k', 'aa', 'bb', 'x', 0], ['p', 999999], ['h', 'aa', 'b1', 99, 0, 'x']):
        a.game.told(p, e)                             # Ben may only speak for Ben
    assert a.game.me.hp == hp and a.game.me.alive
    a.game.told(p, ['h', 'aa', 'bb', 40, 0, 'MP5 Navy'])
    assert a.game.me.hp < hp
    assert clean_code(' #ab-cde9') == 'ABCDE' and all(len(new_code()) == 5 == len(clean_code(new_code())) for _ in range(50))


which = sys.argv[1] if len(sys.argv) > 1 else 'all'
for f in (match, handover, rules):
    if which in (f.__name__, 'all'):
        f()
        print(f.__name__, 'ok')

"""Buy menu, every weapon, armour, grenades and shield."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'web', 'py'))
from math import atan2, pi
import town
from arsenal import WEAPONS, WARES, GUNS, BOTS
from game import Game, Rider
w = town.saffron_wells()
bad = 0


def ok(n, v):
    global bad
    bad += not v
    if not v or '-v' in sys.argv or n[0] == '*':
        print('ok  ' if v else 'FAIL', n)


def duel(team, gap=200):
    g = Game(w, 'skirmish', team, 0, 1, seed=3)
    foe = Rider(w.col, 'Foe', 1 - team, True)
    foe.remote = False
    g.riders.append(foe)
    g.spawn(foe, 0)
    foe._x = None
    g._bot = lambda r, dt: (0.0, 0.0, False, False, False)
    m = g.me.m
    g.me.cash = 16000
    return g, foe


idle = dict(fwd=0, side=0, jump=False, duck=False, fire=False)
fire = dict(idle, fire=True)


def face(g, foe, gap=200, look=0.0):
    """Stand them in the open on the western road."""
    g.me.m.place(-1500, -40, 37); foe.m.place(-1500 + gap, -40, 37)
    foe.m.vx = foe.m.vy = 0
    foe.hp, foe.alive = 100, True
    g.me.yaw, g.me.pitch, g.me.punch, foe.yaw = 0.0, look, 0.0, 0.0
    foe.safe_until = g.me.safe_until = 0


for team in (0, 1):
    for page, items in WARES[team].items():
        for k in items:
            g, foe = duel(team)
            if k in ('glock', 'usp'):                          # each side starts with one of these
                del g.me.guns[k if k in g.me.guns else next(q for q in g.me.guns if q != 'knife')]
            why = g.buy(g.me, k)
            if k == 'kit':
                ok('a defuse kit is refused', why)
                continue
            ok('%s buys %s (%s)' % (('T', 'CT')[team], k, why), why == '')
            if k not in WEAPONS:
                continue
            W = WEAPONS[k]
            ok('%s costs its price' % k, g.me.cash == 16000 - W.price)
            ok('%s has a model' % k, k in GUNS)
            if W.slot == 4:
                g.me.switch(k)
                n = g.me.guns[k][0]
                g.me.next_fire = 0
                g.tick(idle); g.tick(fire)
                ok('%s is thrown' % k, len(g.pots) == 1 and g.me.guns.get(k, [0])[0] == n - 1 and g.me.cur != k)
                continue
            ok('%s comes with one magazine' % k, g.me.guns[k] == [W.mag, 0])
            ok('%s twice is refused' % k, g.buy(g.me, k))
            ok('%s ammo' % k, g.buy(g.me, 'ammo%d' % W.slot) == '' and g.me.guns[k] == [W.mag, W.reserve])
            for mode in range(2 if W.alt or W.zoom else 1):
                g.me.guns[k][0] = W.mag
                g.me.reload_at = 0
                if mode:
                    g.me.next_fire = 0
                    g.alt(g.me)
                    g.me.next_fire = 0
                hits = 0
                face(g, foe)
                for i in range(300):
                    foe.m.place(-1300, -40, 37)
                    foe.hp = was = 1000
                    if i == 0:
                        print('   ', k, mode, 'over', g.over, 'score', g.score, 'left', g.left) if g.over is not None else None
                    g.me.pitch = -g.me.punch
                    g.tick(fire if i % 4 < 2 else idle)
                    hits += foe.hp < was or not foe.alive
                    if not foe.alive:
                        foe.alive, foe.hp = True, 100
                ok('%s hits%s (%d)' % (k, ' in its other mode' if mode else '', hits), hits)
            g.me.guns[k] = [1, W.reserve]
            g.me.reload_at = g.me.next_fire = 0
            g.reload(g.me)
            for _ in range(1500):
                g.tick(idle)
                if not g.me.alive:
                    break
                g.me.hp = 100
            ok('%s reloads' % k, g.me.guns[k][0] == W.mag)
    other = [k for k, v in WEAPONS.items() if v.team == 1 - team]
    g, foe = duel(team)
    ok('*the other side\'s guns are refused: ' + ', '.join(other), all(g.buy(g.me, k) for k in other) and g.me.cash == 16000)
# armour
g, foe = duel(0)
loss = {}
for k in ('mp5', 'ak47', 'awp', 'deagle'):
    for arm in (0, 100):
        foe.hp, foe.armour, foe.helmet, foe.alive, foe.safe_until, g.me.flash = 1000, arm, False, True, 0, g.t
        g.hurt(foe, g.me, WEAPONS[k].dmg, False, WEAPONS[k].name)
        loss[k, arm] = round(1000 - foe.hp)
print('*body damage without and with a vest:', loss)
ok('*a vest helps, least against the AWP', loss['mp5', 100] == 13 and loss['ak47', 100] == 28 and loss['awp', 100] == 112)
# shield
foe.shield = foe.up = True
foe.switch('usp') if 'usp' in foe.guns else None
face(g, foe); foe.yaw = pi
g.hurt(foe, g.me, 50, False, 'AK-47'); front = foe.hp
foe.up = True; foe.yaw = 0.0
g.hurt(foe, g.me, 50, False, 'AK-47')
ok('*the shield stops shots from the front only', front == 100 and foe.hp < 100)
# grenades
for kind in ('he', 'flash', 'smoke'):
    g, foe = duel(0)
    foe.armour = 0
    face(g, foe, 300); foe.yaw = pi
    g.me.give(kind)
    g.me.next_fire = 0
    g.throw(g.me, kind)
    p = g.pots[0]
    p[0], p[1], p[2] = [-1230, -40, 40], [0, 0, 0], g.t + .02
    for _ in range(5):
        g.tick(idle)
    ok('*%s: foe %d hp, blind %.1f s, clouds %d' % (kind, foe.hp, max(0, foe.blind - g.t), len(g.smokes)),
       foe.hp < 100 if kind == 'he' else foe.blind > g.t + 1 if kind == 'flash' else g.smoky(g.me.eye(), foe.eye()) and not g.smoky((0, 0, 0), (0, 500, 0)))
# knife
g, foe = duel(0)
for back in (0, 1):
    face(g, foe, 50); foe.yaw = 0.0 if back else pi
    g.me.switch('knife'); g.me.next_fire = 0
    g.alt(g.me)
    ok('*knife stab %s: %d hp left' % ('from behind' if back else 'from the front', foe.hp), foe.hp == 35 if not back else not foe.alive)
sys.exit(bad)

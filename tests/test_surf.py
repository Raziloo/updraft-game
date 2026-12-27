"""Headless checks: every line on both maps can be ridden by the player's own physics.
Usage: test_surf.py [harbour|drop|chalk]   (all when omitted)"""
import sys, os
from math import hypot
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'web', 'py'))
from physics import *
import world as W
from pilot import Pilot
bad = 0


def ride(w, m, pts):
    p, t, top = Pilot(pts), 0.0, 0.0
    while t < 60:
        wd = p.steer(m, .01)
        if wd is None:
            break
        m.step(.01, *wd, 250)
        t += .01
        top = max(top, m.speed())
        if m.z < w.kill_z:
            return False, t, top
    for _ in range(300):
        m.step(.01, 0, 0, 250)
    return m.ground and abs(m.z - pts[-1][2]) < 30, t, top


def check(name, w, start, vel, pts):
    global bad
    m = Mover(w.col)
    m.place(*start, vel)
    ok, t, top = ride(w, m, pts)
    bad += not ok
    print(' ', 'landed' if ok else 'FELL  ', name, f'{t:.1f}s, top speed {top:.0f}')


def cannon(w, k):
    T = w.towers[0]
    src = (T['x'], T['y'], T['z1'] + 170)
    return src, W.shot(src, *T['targets'][k][1:])


which = sys.argv[1] if len(sys.argv) > 1 else ''
if which in ('', 'harbour'):
    w = W.cloud_harbour()
    print(w.name)
    for team in (0, 1):
        for k, r in enumerate(w.routes[team]):
            check(f'team {team} lane {k}', w, w.spawns[team][k % 4][:3], (0, 0, 0), r)
    for k, pts in w.loops:
        check(w.towers[0]['targets'][k][0] + ' from the cannon', w, *cannon(w, k), pts)
    x, y, z, _, v = w.pads[0]
    check('mortar pad shortcut', w, (x, y, z + 36), v, w.routes[0][1][1:])
    c, _, _, land, t, _ = w.gates[0]
    check('slip hoop shortcut', w, c, W.shot(c, land, t), w.loops[1][1][34:])
if which in ('', 'drop'):
    w = W.long_drop()
    print(w.name)
    for a, b, c in (w.tours[0], w.tours[1]):
        check('first half', w, w.spawns[0][1][:3], (0, 0, 0), a[1])
    for tr in (w.tours[0], w.tours[2]):
        check('second half via ' + w.towers[0]['targets'][tr[1][1]][0], w, *cannon(w, tr[1][1]), tr[2][1])
if which in ('', 'chalk'):
    w = W.chalk_sound()
    print(w.name)
    for team in (0, 1):
        for k, r in enumerate(w.routes[team]):
            check(f'team {team} way {k}', w, w.spawns[team][k % 4][:3], (0, 0, 0), r)
    for k, pts in w.loops:
        check(w.towers[0]['targets'][k][0] + ' from the cannon', w, *cannon(w, k), pts)
    for i, (x, y, z, _, v) in enumerate(w.pads):            # a pad throws you onto the platform, or up into the tower
        m = Mover(w.col)
        m.place(x, y, z + 36, v)
        t = 0
        while t < 6 and not (t > .3 and m.ground) and not (hypot(m.x, m.y) < 205 and m.z < w.towers[0]['z1']):
            m.step(.01, 0, 0, 250)
            t += .01
        ok = m.ground if i % 2 == 0 else hypot(m.x, m.y) < 205
        bad += not ok
        print(' ', 'ok    ' if ok else 'MISSED', 'pad', i, [round(q) for q in (m.x, m.y, m.z)])
sys.exit(bad)

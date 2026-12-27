"""Plays the real rules without a browser. Usage: test_game.py [skirmish|town [seed]|run|laps]"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'web', 'py'))
import world, town
from game import *
idle = dict(fwd=0, side=0, jump=False, duck=False, fire=False)


def drive(g, tour, ticks):
    """Ride as the player: turn the pilot's wish into look direction plus W."""
    r, seen = g.me, {}
    for _ in range(ticks):
        wd = tour.steer(r.m, TICK) or (0, 0)
        if r.load:                                  # aim the cannon by looking
            land = r.load[0]['targets'][tour.target][1]
            r.yaw = atan2(land[1] - r.load[0]['y'], land[0] - r.load[0]['x'])
        elif wd[0] or wd[1]:
            r.yaw = atan2(wd[1], wd[0])
        g.tick(dict(idle, fwd=1 if (wd[0] or wd[1]) and not r.load else 0))
        for e in g.events:
            if len(e) > 1 and e[1] is r or e[0] in ('ring', 'finish', 'raced'):
                seen[e[0]] = seen.get(e[0], 0) + 1
                if e[0] == 'cannon':
                    tour.fired()
        g.events.clear()
        if g.over is not None:
            break
    return seen


which = sys.argv[1] if len(sys.argv) > 1 else 'all'
if which in ('skirmish', 'all'):
    g = Game(world.cloud_harbour(), 'skirmish', 0, 9, 1, seed=4)
    n, t0, seen = 14000, time.time(), {}
    for i in range(n):
        g.tick(idle)
        for e in g.events:
            seen[e[0]] = seen.get(e[0], 0) + 1
        g.events.clear()
    print('skirmish: %.0f us/tick' % ((time.time() - t0) / n * 1e6), 'score', g.score, seen)
    assert sum(g.score) > 5 and seen['cannon'] > 2
if which in ('chalk', 'all'):
    w = world.chalk_sound()
    for seed in (1, 2):
        g = Game(w, 'skirmish', 0, 9, 1, seed=seed)
        g.me.bot = True
        g.spawn(g.me, 0)
        seen = {}
        for _ in range(30000):
            g.tick(None)
            for e in g.events:
                seen[e[0]] = seen.get(e[0], 0) + 1
            g.events.clear()
        print('chalk', seed, 'score', g.score, seen, 'on the quay now', sum(r.m.ground and abs(r.m.z + 84) < 30 for r in g.riders))
        assert seen.get('kill', 0) > 8 and seen.get('fell', 0) < 40
if which in ('town', 'all'):
    w = town.saffron_wells()
    g = Game(w, 'skirmish', 0, 9, 1, seed=int(sys.argv[2]) if len(sys.argv) > 2 else 4)
    n, t0, seen, still, worst, last = 14000, time.time(), {}, {}, 0, {}
    lo, hi = w.bounds
    for i in range(n):
        g.tick(idle)
        for e in g.events:
            seen[e[0]] = seen.get(e[0], 0) + 1
        g.events.clear()
        if i % 50 == 0:
            for r in g.riders:
                if not r.bot or not r.alive:
                    still[r.name] = 0
                    continue
                m = r.m
                assert lo[0] <= m.x <= hi[0] and lo[1] <= m.y <= hi[1] and m.z > lo[2], (r.name, m.x, m.y, m.z)
                a = last.get(r.name)
                if a and hypot(m.x - a[0], m.y - a[1]) < 40:
                    still[r.name] = still.get(r.name, 0) + .5
                    worst = max(worst, still[r.name])
                    if still[r.name] == 12: print('  slow:', r.name, 'at', int(m.x), int(m.y), int(m.z), 'node', r.node, w.spots[r.node], 'foe', r.foe and r.foe.name)
                else:
                    last[r.name], still[r.name] = (m.x, m.y), 0
    print('town: %.0f us/tick' % ((time.time() - t0) / n * 1e6), 'score', g.score, seen, 'longest a bot stood still %.1fs' % worst)
    assert min(g.score) > 0 and sum(g.score) > 5 and worst < 15
if which in ('run', 'all'):
    w = world.long_drop()
    for k in (0, 2):
        g = Game(w, 'run', seed=1)
        seen = drive(g, Tour(w, w.tours[k]), 9000)
        print('run via', w.towers[0]['targets'][w.tours[k][1][1]][0], 'over', g.over, '%.2fs' % (g.run_t or 0), 'ring', g.ring + 1, 'of', len(w.rings), seen)
        assert g.over == 3
if which in ('laps', 'all'):
    w = world.cloud_harbour()
    g = Game(w, 'laps', 0, 5, 1, seed=2)
    seen = drive(g, Tour(w, [('tower', w.loops[0][0]), ('ride', w.loops[0][1])], loop=True), 16000)
    print('laps', ['%.1f' % t for t in g.lap_times], 'place', g.place(), 'over', g.over, seen, [(r.name, r.lap) for r in g.riders])
    assert g.over == 4

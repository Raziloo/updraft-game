"""Checks a map file against the loader: test_bsp.py <file.bsp>"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'web', 'py'))
import types
for k in ('js', 'pyodide', 'pyodide.ffi'):                    # the renderer's browser parts are not used here
    sys.modules[k] = types.ModuleType(k)
sys.modules['js'].Float32Array = sys.modules['js'].Uint8Array = sys.modules['js'].Uint16Array = sys.modules['pyodide.ffi'].to_js = None
from bsp import BspWorld
from game import Game
t0 = time.time()
w = BspWorld(open(sys.argv[1], 'rb').read())
print('%.2f s, %d triangles, %d pictures, %d ports, %d pushes' % (time.time() - t0, len(w.verts) // 36, len(w.images), len(w.ports), len(w.pushes)))
idle = dict(fwd=0, side=0, jump=False, duck=False, fire=False)
bad = 0


def ok(n, v):
    global bad
    bad += not v
    print('ok  ' if v else 'FAIL', n)


for team in (0, 1):
    for s in w.spawns[team]:
        g = Game(w, 'free')
        m = g.me.m
        m.place(*s[:3])
        for _ in range(100):
            g.tick(idle)
        ok('spawn %d stands at %s' % (team, [round(c) for c in (m.x, m.y, m.z)]), m.ground and abs(m.x - s[0]) < 1 and abs(m.z - s[2]) < 60)
for p, to, _ in w.ports:
    g = Game(w, 'free')
    m, seen = g.me.m, []
    m.place(*p.mid[:2], p.hi[2] + 40)
    for _ in range(250):
        g.tick(idle)
        seen += [e[2] for e in g.events if e[0] == 'port']
        g.events.clear()
    ok('teleport to %s: %s, stands %s' % (p.ent['target'], seen[:3], m.ground), seen[:1] == [p.ent['target']])
for k in w.pushes:
    g = Game(w, 'free')
    m = g.me.m
    m.place(*k[0].mid)
    m.z = max(k[0].lo[2] + 40, min(k[0].hi[2] - 40, k[0].lo[2] + 60))
    top = 0
    for _ in range(150):
        g.tick(idle)
        top = max(top, m.speed(), m.vz)
    print('     push', [round(c) for c in k[1]], 'from', [round(c) for c in k[0].mid], 'reached', round(top), 'now at', [round(c) for c in (m.x, m.y, m.z)])
# surf from the start: walk out, step off to one side, then hold the strafe key into the ramp
rides = []
for off in range(-60, 61, 10):
    for side in (-1, 1):
        g = Game(w, 'free')
        m = g.me.m
        a = w.spawns[1][0]
        x0 = sum(s[0] for t in w.spawns for s in t) / sum(len(t) for t in w.spawns)
        m.place(x0 + off, min(s[1] for t in w.spawns for s in t) - 40, a[2])
        g.me.yaw = -1.5708
        t_surf = fast = far = 0
        for i in range(900):
            air = not m.ground
            g.tick(dict(fwd=0 if air else 1, side=side if air else 0, jump=False, duck=False, fire=False))
            if any(e[0] == 'port' for e in g.events):
                break
            g.events.clear()
            t_surf += m.surf > 0
            fast = max(fast, m.speed())
        rides.append((t_surf / 100, round(fast), off, side))
rides.sort(reverse=True)
print('     best simple rides (seconds on ramps, top speed, start, key):', rides[:4])
ok('a ramp can be surfed from the start', rides[0][0] > 1 and rides[0][1] > 600)
# doors, buttons, glass, bots
g = Game(w, 'skirmish', bots=7, seed=2)
for p in w.moving:
    if p.kind == 'func_breakable':
        g.crack(tuple(p.mid), 1000, p)
        ok('glass breaks', p.gone and not any(w.look(p)))
for b in w.touch:
    w.press(g, b)
for p in w.moving:
    if p.kind == 'func_door':
        w.open(g, p)
for _ in range(150):
    g.tick(idle)
ok('doors open: %s' % [(p.kind, round(p.swing, 2)) for p in w.moving if p.kind != 'func_breakable'], all(p.swing > .9 for p in w.moving if p.kind != 'func_breakable'))
t0 = time.time()
for _ in range(6000):
    g.tick(idle)
print('     a minute with 7 bots: %.1f s, kills %s, bots standing %d' % (time.time() - t0, g.score, sum(r.m.ground for r in g.riders if r.bot)))
Game(w, 'free')
ok('a new game closes everything again', not any(p.gone or p.swing for p in w.moving))
sys.exit(bad)

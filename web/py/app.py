"""Browser shell: input, camera, HUD, menus and the frame loop."""
import gc
import hashlib
import json
import random
from array import array
import traceback
from math import sin, cos, pi, atan2, sqrt, hypot, radians, degrees
from js import document, window, performance
from pyodide.ffi import create_proxy
import world as worlds
import town
import soldier
from arsenal import WEAPONS, NADES, GEAR, MENU, WARES, GUNS, MUZZLE, model
from game import Game, TEAMS, TICK, LAPS, LOAD_TIME, view_dir
from render import Renderer, build, CREAM, BRASS, MUSTARD, TEAM_COLOR, DARKWOOD, SLATE
from audio import Audio
from bsp import BspWorld
from netplay import Room, new_code, clean_code, clean_name

class Link:
    """Hands room states to and from net.js."""
    me = property(lambda self: window.net.me)

    def send(self, text):
        window.net.send(text)

    def poll(self):
        return json.loads(window.net.take())


clock = lambda: performance.now() / 1000
KEYS = {'KeyW': 'f', 'KeyS': 'b', 'KeyA': 'l', 'KeyD': 'r', 'Space': 'jump', 'KeyC': 'duck',
        'ShiftLeft': 'duck', 'ArrowLeft': 'tl', 'ArrowRight': 'tr', 'ArrowUp': 'f', 'ArrowDown': 'b'}
el = lambda i: document.getElementById(i)


class App:
    def __init__(self):
        self.cfg = dict(sens=2.2, fov=95, vol=.6, hop=True, bots=7, skill=1, team=0, best2=0, race=0, gfx=-1, map=0, res=0, nick='', step=-1, v=2)
        try:
            old = json.loads(window.localStorage.getItem('updraft') or '{}')
            if old and 'v' not in old:                          # saved before Graphics had an automatic setting
                old = {k: v for k, v in old.items() if k not in ('gfx', 'res')}
            self.cfg.update(old)
        except Exception:                                       # private windows may refuse: play without saved settings
            pass
        self.cache, self.keep = {}, []
        self.ren, self.audio = Renderer(el('view')), Audio()
        self.audio.vol = self.cfg['vol']
        self.worlds = {}
        self.file, self.wads, self.seen = None, {}, {}          # the player's map file: (name, data, key)
        self.keys, self.mouse, self.touch = set(), set(), {}
        self.stick = (0.0, 0.0)
        self.playing = self.paused = self.locked = False
        self.wheel_jump = 0
        self.fx, self.parts, self.smoke, self.blast, self.kind = [], [], [], None, 'town'
        self.steps = 0.0
        self.acc, self.last, self.clock = 0.0, 0.0, 0.0
        self.ms = self.work = self.count = self.slow = 0
        self.kick = self.bob = self.roll = 0.0
        self.shop = False                                       # or the open page of the buy menu: 'main', or its number
        self.nvg = False
        self.feed = []
        self.game = None
        self.room, self.code, self.joining = None, '', None
        self.prev, self.cam = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 0.0)
        self.dead = []
        self.set_lines()
        self.use(town.saffron_wells)
        self.demo = Game(self.world, 'skirmish', 0, 7, 1)
        self.demo.me.bot = True
        self.demo.spawn(self.demo.me, 0)
        self.bind()
        self.show_cfg()
        gc.collect()
        gc.freeze()                                             # the maps never change: leave them out of clean-ups, which stopped the game
        gc.set_threshold(20000, 20, 100)

    def set_lines(self):
        """Picture height: 1080 lines, unless this is a phone or the player picked another."""
        small = window.matchMedia('(pointer:coarse)').matches
        self.pace()
        self.ren.lines = {1: 720, 2: 900, 3: 1080, 4: 1440}.get(int(self.cfg['res']), int(self.cfg['res']) or (720 if small else 1080))

    # Automatic graphics: (effects, sharpness), best first. Starts from the kind of graphics card, then follows the measured speed
    STEPS = ((2, 1.0), (1, 1.0), (1, .8), (0, .8), (0, .667), (0, .5))

    def pace(self):
        self.ms = self.work = self.count = self.slow = 0
        if self.cfg['gfx'] >= 0:
            self.ren.quality, self.ren.scale = int(self.cfg['gfx']), 1.0
            return
        if not 0 <= self.cfg['step'] < len(self.STEPS):
            card = self.ren.card.lower()
            strong = any(k in card for k in ('rtx', 'gtx', 'radeon rx', 'radeon pro', 'quadro', 'apple m', 'arc(tm) a', 'arc(tm) b'))
            self.cfg['step'] = 5 if self.ren.software else 0 if strong else 3
        self.ren.quality, self.ren.scale = self.STEPS[self.cfg['step']]

    def measure(self, gap, work):
        """Average over 45 frames; twice too slow in a row means one step down."""
        if gap > 250:                                            # the tab was away
            return
        self.ms += gap
        self.work += work
        self.count += 1
        if self.count < 45:
            return
        ms, work = self.ms / self.count, self.work / self.count
        self.ms = self.work = self.count = 0
        self.text('perf', '%d frames a second. %s, %d lines. Game code %.1f ms. %s' % (round(1000 / ms), ('Low', 'Medium', 'High')[self.ren.quality], self.ren.size[1] if self.ren.size else 0, work,
                  'This browser is not using the graphics card: turn on graphics acceleration in its settings and restart it.' if self.ren.software else self.ren.card))
        self.slow = self.slow + 1 if ms > 20.5 else 0
        if self.cfg['gfx'] < 0 and (self.slow > 1 or self.slow and ms > 34) and self.cfg['step'] < len(self.STEPS) - 1:
            self.cfg['step'] = min(len(self.STEPS) - 1, self.cfg['step'] + (2 if ms > 34 else 1))
            self.pace()
            self.save()

    def use(self, make):
        k = make if make == 'file' else make.__name__
        if k == 'file':
            self.build_file()
            self.show_file()
        elif k not in self.worlds:
            w = make()
            self.worlds[k] = (w, build(w))
        self.world, verts = self.worlds[k]
        for p in self.world.pickups:
            p[2] = 0.0
        self.seen = {}
        self.ren.load(self.world, verts)

    # --- map files
    def opened(self, name, buf, saved=False):
        """A file from the player's computer, from the office server or kept from last time. Returns '' or what is wrong."""
        try:
            data = buf.to_bytes()
            found = [(name, data)]
            if data[:2] == b'PK':
                import io
                import zipfile
                z = zipfile.ZipFile(io.BytesIO(data))
                found = [(i.filename, z.read(i)) for i in z.infolist() if i.filename.lower().endswith(('.bsp', '.wad')) and i.file_size < 64e6]
            maps = 0
            for n, d in found:
                n = n.replace('\\', '/').split('/')[-1]
                if d[:4] == b'WAD3':
                    self.wads[n] = d
                    maps += 1
                elif d[:4] == b'\x1e\0\0\0':
                    self.file = (n[:-4][:24], d, hashlib.sha256(d).hexdigest()[:16])
                    maps += 1
            if not maps:
                return 'There is no Counter-Strike 1.6 map in %s. The game needs a .bsp file, or the .zip it came in.' % name
            self.worlds.pop('file', None)
            if self.file and not saved:
                self.build_file()
        except Exception as e:
            self.file = None
            return '%s could not be opened: %s' % (name, e)
        finally:
            self.show_file()
        return ''

    def build_file(self):
        if 'file' not in self.worlds:
            w = BspWorld(self.file[1], self.file[0], list(self.wads.values()))
            self.worlds['file'] = (w, w.verts)
        return self.worlds['file'][0]

    def show_file(self):
        f = self.file
        self.text('file-name', f[0] if f else 'Your map file')
        self.text('file-how', 'Counter-Strike 1.6 map. Team fight, or pick it under Free surf map' if f else 'Open a Counter-Strike 1.6 map (.bsp or .zip) from your computer')
        for i in ('r-file', 'c-file'):
            el(i).disabled = not f
            self.text(i, f[0] if f else 'Map file (open one first)')
        w = self.worlds.get('file')
        if w and w[0].missing:
            self.text('file-msg', 'This map takes %d of its surface pictures from the original game. If you own it, also open halflife.wad (in the folder Half-Life/valve) and they appear.' % w[0].missing)
        else:
            self.text('file-msg', '')

    def lacks(self):
        """In a room: the name of the map file that this player still has to open, if any."""
        q = self.room.set
        if q['map'] == 'file' and (not self.file or self.file[2] != q.get('key')):
            return q.get('title') or 'a map file'

    # --- dom helpers
    def text(self, i, v):
        v = str(v)
        if self.cache.get(i) != v:
            self.cache[i] = v
            el(i).textContent = v

    def cls(self, i, name, on):
        k = (i, name)
        if self.cache.get(k) != on:
            self.cache[k] = on
            el(i).classList.toggle(name, on)

    def on(self, target, ev, fn, **opt):
        def safe(e):
            try:
                fn(e)
            except Exception:
                self.crash()
        p = create_proxy(safe)
        self.keep.append(p)
        if opt:
            from render import _obj
            target.addEventListener(ev, p, _obj(**opt))
        else:
            target.addEventListener(ev, p)

    def crash(self):
        self.playing = False
        self.text('error', traceback.format_exc()[-900:])
        self.cls('error', 'show', True)

    def save(self):
        try:
            window.localStorage.setItem('updraft', json.dumps(self.cfg))
        except Exception:
            pass

    def show_cfg(self):
        c = self.cfg
        for k in ('sens', 'fov', 'vol', 'bots'):
            el('c-' + k).value = str(c[k])
        self.text('v-sens', '%.1f' % c['sens'])
        self.text('v-fov', int(c['fov']))
        self.text('v-vol', '%d%%' % round(c['vol'] * 100))
        self.text('v-bots', int(c['bots']))
        el('c-hop').checked = bool(c['hop'])
        for k in ('skill', 'gfx', 'map', 'res'):
            el('c-' + k).value = str(c[k])
        for t in (0, 1):
            for b in ('team%d', 'rteam%d'):
                el(b % t).setAttribute('aria-pressed', 'true' if c['team'] == t else 'false')
        self.text('best', 'Best %.2f s' % c['best2'] if c['best2'] else 'No time yet')
        self.text('race', 'Best lap %.1f s' % c['race'] if c['race'] else 'No lap yet')

    # --- input
    def bind(self):
        cv = el('view')
        for m in ('chalk', 'town', 'skirmish', 'laps', 'run', 'free'):
            self.on(el('go-' + m), 'click', lambda e, m=m: self.start(m))
        self.on(el('go-file'), 'click', lambda e: self.start('file') if self.file else el('pick').click())
        for t in (0, 1):
            self.on(el('team%d' % t), 'click', lambda e, t=t: self.set('team', t))
        for k in ('sens', 'fov', 'vol', 'bots'):
            self.on(el('c-' + k), 'input', lambda e, k=k: self.set(k, float(e.target.value) if k != 'bots' else int(e.target.value)))
        for k in ('skill', 'gfx', 'map', 'res'):
            self.on(el('c-' + k), 'change', lambda e, k=k: self.set(k, int(e.target.value)))
        self.on(el('c-hop'), 'change', lambda e: self.set('hop', bool(e.target.checked)))
        self.on(el('mk-room'), 'click', lambda e: self.connect(new_code(), True))
        self.on(el('join'), 'submit', lambda e: (e.preventDefault(), self.connect(clean_code(el('code').value), False)))
        self.on(el('nick'), 'change', lambda e: self.set('nick', clean_name(e.target.value) if e.target.value.strip() else ''))
        self.on(el('room-go'), 'click', lambda e: self.room and self.room.start())
        self.on(el('room-out'), 'click', lambda e: self.leave_room())
        self.on(el('back'), 'click', lambda e: self.lobby())
        self.on(el('copy'), 'click', lambda e: self.copy_code())
        for t in (0, 1):
            self.on(el('rteam%d' % t), 'click', lambda e, t=t: (self.set('team', t), self.room and setattr(self.room, 'team', t)))
        for k in ('map', 'bots', 'skill'):
            self.on(el('r-' + k), 'change', lambda e, k=k: self.change(k, e.target.value if k == 'map' else int(e.target.value)))
        self.on(document, 'visibilitychange', lambda e: self.room and self.room.hide(bool(document.hidden), clock()))
        self.on(window, 'pagehide', lambda e: window.net.leave())
        el('code').value = clean_code(window.location.hash)     # http://.../#ABCDE fills in the code
        el('nick').value = self.cfg['nick']
        self.on(el('resume'), 'click', lambda e: self.resume())
        self.on(el('again'), 'click', lambda e: self.start(self.kind))
        self.on(el('quit'), 'click', lambda e: self.leave_room() if self.room else self.menu())
        self.on(document, 'keydown', self.key_down)
        self.on(document, 'keyup', lambda e: self.keys.discard(KEYS.get(e.code)))
        self.on(document, 'pointerlockchange', self.lock_change)
        self.on(window, 'blur', lambda e: (self.keys.clear(), self.mouse.clear()))
        self.on(cv, 'contextmenu', lambda e: e.preventDefault())
        self.on(cv, 'pointerdown', self.ptr_down)
        self.on(window, 'pointermove', self.ptr_move)
        self.on(window, 'pointerup', self.ptr_up)
        self.on(window, 'pointercancel', self.ptr_up)
        self.on(cv, 'wheel', self.wheel, passive=False)
        for b in ('jump', 'fire', 'duck'):
            self.on(el('t-' + b), 'pointerdown', lambda e, b=b: (e.preventDefault(), (self.mouse if b == 'fire' else self.keys).add(0 if b == 'fire' else b)))
            for ev in ('pointerup', 'pointercancel', 'pointerleave'):
                self.on(el('t-' + b), ev, lambda e, b=b: (self.mouse if b == 'fire' else self.keys).discard(0 if b == 'fire' else b))
        self.on(el('t-swap'), 'click', lambda e: self.cycle(1))
        self.on(el('t-shop'), 'click', lambda e: self.toggle_shop())
        self.on(el('t-pause'), 'click', lambda e: self.pause())
        for i in range(10):
            self.on(el('buy%d' % i), 'click', lambda e, i=i: self.press(i))

    def set(self, k, v):
        self.cfg[k] = v
        if k == 'vol':
            self.audio.volume(v)
        if k == 'gfx':
            self.cfg['step'] = -1                                # choosing Automatic again starts the search afresh
        if k in ('gfx', 'res'):
            self.set_lines()
        self.show_cfg()
        self.save()

    def change(self, k, v):
        if self.room:
            if v == 'file':
                if not self.file:
                    return
                self.room.change('key', self.file[2])
                self.room.change('title', clean_name(self.file[0]))
            self.room.change(k, v)

    def lock(self):
        try:
            p = el('view').requestPointerLock()
            if p:                                       # refused in some frames: mouse still steers unlocked
                quiet = create_proxy(lambda *a: None)
                self.keep.append(quiet)
                p.catch(quiet)
        except Exception:
            pass

    def lock_change(self, e):
        now = bool(document.pointerLockElement)
        if self.locked and not now and self.playing and not self.shop and self.game.over is None:
            self.pause()
        self.locked = now

    def key_down(self, e):
        c = e.code
        if not self.playing:
            if self.paused and c in ('Escape', 'KeyP'):
                self.resume()
            return
        if e.ctrlKey or e.metaKey or e.altKey:
            return
        if c in KEYS or c in ('Tab', 'Slash'):
            e.preventDefault()
        if c in KEYS:
            self.keys.add(KEYS[c])
        if e.repeat:
            return
        g, me = self.game, self.game.me
        if c in ('Escape', 'KeyP'):
            self.toggle_shop() if self.shop else self.pause()
        elif c == 'Tab':
            self.cls('board', 'show', not self.cache.get(('board', 'show')))
        elif c == 'KeyB':
            self.toggle_shop()
        elif c.startswith('Digit') and c[5:] in '0123456789':
            i = int(c[5:])
            if self.shop:
                self.press(i)
            else:
                ks = [k for k in me.guns if WEAPONS[k].slot == i]
                if ks:                                          # 4 again: the next kind of grenade
                    me.switch(ks[(ks.index(me.cur) + 1) % len(ks)] if me.cur in ks else ks[0])
        elif not me.alive:
            return
        elif c == 'KeyR':
            if g.mode == 'run':
                g.restart_run()
            elif g.mode == 'laps':
                self.start('laps')
            elif g.mode == 'free':
                g.spawn(me)
            else:
                g.reload(me)
        elif c == 'KeyE':
            if g.own:
                g.world.use(g, me)
            else:
                g.alt(me)
        elif c in ('Comma', 'Period') and g.mode == 'skirmish':
            self.told(g.buy(me, 'ammo1' if c == 'Comma' else 'ammo2') or 'Ammunition bought')
        elif c == 'KeyN':
            self.nvg = me.night and not self.nvg
            if not me.night:
                self.say('Night vision is in the buy menu under Equipment')
        elif c == 'KeyG':
            g.throw(me)
        elif c == 'KeyQ':
            me.switch(me.last)
        elif c == 'KeyZ' and g.mode == 'free':
            m = me.m
            g.saved = (m.x, m.y, m.z, (m.vx, m.vy, m.vz), me.yaw, me.pitch)
            self.say('Position saved. X returns to it')
        elif c == 'KeyX' and g.mode == 'free' and g.saved:
            s = g.saved
            me.m.place(*s[:4])
            me.yaw, me.pitch = s[4], s[5]
            self.sync()

    def ptr_down(self, e):
        self.audio.start()
        if not self.playing:
            return
        if e.pointerType == 'touch':
            self.cls('hud', 'touch', True)
            side = 'move' if e.clientX < window.innerWidth * .42 else 'look'
            self.touch[e.pointerId] = [side, e.clientX, e.clientY]
            return
        if not self.locked:
            self.lock()
        self.mouse.add(e.button)
        me = self.game.me
        if e.button == 2 and not self.shop:
            self.game.alt(me)

    def ptr_move(self, e):
        if not self.playing:
            return
        t = self.touch.get(e.pointerId)
        if e.pointerType == 'touch':
            if t and t[0] == 'move':
                x, y = (e.clientX - t[1]) / 45, (e.clientY - t[2]) / 45
                self.stick = (max(-1, min(1, x)), max(-1, min(1, y)))
            elif t:
                self.look((e.clientX - t[1]) * 2.6, (e.clientY - t[2]) * 2.6)
                t[1], t[2] = e.clientX, e.clientY
            return
        if not self.shop and performance.now() > self.settle:
            self.look(e.movementX, e.movementY)

    def look(self, dx, dy):
        me = self.game.me
        k = radians(self.cfg['sens'] * .022) * (me.w.zoom[me.zoomed - 1] / 90 if me.zoomed else 1)
        me.yaw = (me.yaw - dx * k) % (2 * pi)
        me.pitch = max(-1.54, min(1.54, me.pitch - dy * k))

    def ptr_up(self, e):
        t = self.touch.pop(e.pointerId, None)
        if t and t[0] == 'move':
            self.stick = (0.0, 0.0)
        self.mouse.discard(e.button)

    def wheel(self, e):
        e.preventDefault()
        if self.playing:
            if e.deltaY > 0:
                self.wheel_jump = 3
            else:
                self.cycle(1)

    def cycle(self, d):
        me = self.game.me
        ks = sorted(me.guns, key=lambda k: WEAPONS[k].slot)
        if ks:
            me.switch(ks[(ks.index(me.cur) + d) % len(ks)] if me.cur in ks else ks[0])

    # --- flow
    def start(self, mode):
        self.audio.start()
        c = self.cfg
        maps = (worlds.cloud_harbour, worlds.long_drop, town.saffron_wells, worlds.chalk_sound, 'file' if self.file else worlds.cloud_harbour)
        self.use('file' if mode == 'file' else maps[3] if mode == 'chalk' else maps[2] if mode == 'town' else maps[1] if mode == 'run' else maps[int(c['map'])] if mode == 'free' else maps[0])
        self.kind = mode
        if mode in ('town', 'chalk', 'file'):
            mode = 'skirmish'
        self.dead = []
        self.game = self.room.enter(self.world) if self.room else \
            Game(self.world, mode, c['team'] if mode == 'skirmish' else 0, int(c['bots']), int(c['skill']))
        self.ending = 0
        self.fx, self.parts, self.feed = [], [], []
        self.text('feed', '')
        self.text('who', '')
        self.cls('board', 'show', False)
        self.shop = False
        self.cls('shop', 'show', False)
        self.resume()
        self.sync()
        self.say({'town': 'Three ways through: market, stepped well, caravan yard. B opens the buy menu',
                  'chalk': 'Left: the long scoop. Right: the switchback. Walk off beside a ramp and hold into it. B opens the buy menu',
                  'file': 'E opens doors and presses buttons. B opens the buy menu for a few seconds after you start',
                  'skirmish': 'Walk off the dock and hold into a ramp. B opens the buy menu',
                  'laps': 'Into the tower, ride the wind, look where you want the cannon to fire',
                  'run': 'The clock starts when you leave the dock. R restarts',
                  'free': 'No clock, no rivals. Z saves a spot, X returns to it'}[self.kind], 6)

    def sync(self):
        m = self.game.me.m
        self.prev = (m.x, m.y, m.z)

    def resume(self):
        self.playing, self.paused = True, False
        self.keys.clear()
        self.mouse.clear()
        for i in ('menu', 'pause', 'room'):
            self.cls(i, 'show', False)
        self.cls('hud', 'show', True)
        self.last, self.acc = performance.now(), 0.0
        self.settle = self.last + 250          # ignore leftover mouse travel from the menu click
        if not window.matchMedia('(pointer:coarse)').matches:
            self.lock()
        else:
            self.cls('hud', 'touch', True)

    def pause(self, title='Paused'):
        self.playing, self.paused = False, title == 'Paused'
        self.keys.clear()
        self.mouse.clear()
        self.stick = (0.0, 0.0)
        net = bool(self.room)                                   # friends play on, so there is no real pause
        self.text('p-title', 'The match goes on' if net and self.paused else title)
        self.cls('again', 'hide', net)
        self.cls('back', 'hide', not net or self.paused)
        self.text('quit', 'Leave the room' if net else 'Main menu')
        self.cls('resume', 'hide', title != 'Paused')
        self.cls('pause', 'show', True)
        self.audio.rush(0, False)
        if document.pointerLockElement:
            document.exitPointerLock()

    def menu(self):
        self.playing = self.paused = False
        self.game = None
        self.use(town.saffron_wells)
        self.cls('pause', 'show', False)
        self.cls('hud', 'show', False)
        self.cls('menu', 'show', True)
        self.show_cfg()

    # --- rooms
    def note(self, s=''):
        self.text('net-msg', s)

    def connect(self, code, create):
        """Create or join. The answer comes later: see `rooms`."""
        if len(code) < 5:
            self.note('A room code has five letters.')
            return
        nick = el('nick').value
        self.set('nick', clean_name(nick) if nick.strip() else '')
        self.joining, self.code = create, code
        self.note('Opening a room' if create else 'Looking for room ' + code)
        window.net.join(code)

    def rooms(self):
        """Once a frame, whatever is on screen."""
        state, now = window.net.state, clock()
        if state == 'lost':
            why = window.net.why
            self.leave_room()
            self.note(why)
        elif state == 'on' and self.joining is not None:
            self.room = Room(Link(), self.cfg['nick'] or 'Player', self.cfg['team'], self.joining, now)
            self.joining = None
            if self.room.hosting:
                self.lobby()
        room = self.room
        if not room:
            return
        room.tick(now)
        if room.missing(now):
            code = self.code
            self.leave_room()
            self.note('There is no room %s. Check the code with your friend.' % code)
        elif room.found:
            if room.team != self.cfg['team']:
                self.set('team', room.team)
            if room.to_enter() and not self.lacks():
                self.start(room.set['map'])
            elif not self.game:
                self.lobby()

    def lobby(self):
        if self.game:
            self.room.game = None
            self.menu()
        self.note()
        self.cls('menu', 'show', False)
        self.cls('room', 'show', True)
        room = self.room
        self.text('room-code', self.code)
        url = window.net.url
        self.text('room-how', 'Friends open %s, type this code and press Join.' % (url or 'this same page'))
        rows = room.roster(clock())
        if self.cache.get('people') != rows:
            self.cache['people'] = rows
            box = el('people')
            box.textContent = ''
            for _, name, team, host, me in rows:
                li = document.createElement('li')
                li.className = 't%d' % team
                for s in (name + (' (you)' if me else ''), 'Host' if host else TEAMS[team]):
                    q = document.createElement('span')
                    q.textContent = s
                    li.appendChild(q)
                box.appendChild(li)
            self.text('room-n', '%d player%s here' % (len(rows), '' if len(rows) == 1 else 's'))
        key = (room.hosting, tuple(room.set.items()))
        if self.cache.get('room-set') != key:
            self.cache['room-set'] = key
            for k in ('map', 'bots', 'skill'):
                el('r-' + k).value = str(room.set[k])
                el('r-' + k).disabled = not room.hosting
        self.cls('room-go', 'hide', not room.hosting)
        self.text('room-wait', 'This room plays the map %s. Open the same file on this computer to go in: press Open a map file.' % self.lacks() if self.lacks() else 'You are the host: choose the map and start when everyone is here. Late friends can still join.' if room.hosting
                  else 'The host starts the match. You will go in by yourself.')

    def copy_code(self):
        done = create_proxy(lambda *a: self.text('copy', 'Copied'))
        fail = create_proxy(lambda *a: self.text('copy', 'Copying is blocked here: read it out'))
        self.keep += [done, fail]
        try:
            window.navigator.clipboard.writeText(self.code).then(done, fail)
        except Exception:                                       # plain http pages have no clipboard
            fail()

    def leave_room(self):
        window.net.leave()
        self.room, self.joining = None, None
        self.cls('room', 'show', False)
        self.text('copy', 'Copy the code')
        self.cache.pop('people', None)
        self.cache.pop('room-set', None)
        if document.pointerLockElement:
            document.exitPointerLock()
        self.note()
        self.menu()

    def toggle_shop(self):
        g = self.game
        if not self.shop and not g.at_dock(g.me):
            self.say('You can only buy where you start, or in a buy zone' if g.mode == 'skirmish' else 'The buy menu is for team fights')
            return
        self.shop = False if self.shop else 'main'
        self.cls('shop', 'show', bool(self.shop))
        if self.shop:
            if self.locked:
                document.exitPointerLock()                      # the mouse can click too
            self.draw_shop()
        elif self.playing and not window.matchMedia('(pointer:coarse)').matches:
            self.lock()

    def draw_shop(self):
        g, me = self.game, self.game.me
        self.text('shop-cash', '$%d' % me.cash)
        page = self.shop
        items = MENU if page == 'main' else WARES[me.team][page]
        self.text('shop-t', 'Buy' if page == 'main' else MENU[page - 1])
        self.text('buy0-n', 'Close' if page == 'main' else 'Back')
        for i in range(1, 9):
            k = items[i - 1] if i <= len(items) else None
            b = 'buy%d' % i
            self.cls(b, 'hide', k is None)
            if k is None:
                continue
            if page == 'main':
                k = {6: 'ammo1', 7: 'ammo2'}.get(i)
                name = MENU[i - 1]
            else:
                name = WEAPONS[k].name if k in WEAPONS else GEAR[k][0]
            w = WEAPONS.get(k)
            self.text(b + '-n', name)
            self.text(b + '-p', '$%d' % g.price(me, k) if k and (page != 'main' or g.price(me, k)) else '')
            self.text(b + '-d', '%s%d damage, %d rounds' % ('%d x ' % w.pellets if w.pellets > 1 else '', w.dmg, w.mag) if w and w.slot < 3 else
                      {'flash': 'Blinds whoever looks at it', 'he': 'Explodes', 'smoke': 'Hides you for 16 seconds', 'vest': 'Protects the body', 'suit': 'Protects body and head', 'night': 'N turns it on and off',
                       'kit': 'No bomb to defuse here', 'shield': 'Right button raises it. No large gun'}.get(k, ''))
            why = g.refuse(me, k) if k else ''
            self.cls(b, 'poor', bool(why) and why != 'You already carry that')
            self.cls(b, 'own', why == 'You already carry that')
            self.icon(el(b + '-c'), k if w else None)

    def icon(self, cv, k):
        """A side view of the weapon, drawn from its model."""
        if self.cache.get(cv.id) == k:
            return
        self.cache[cv.id] = k
        cv.classList.toggle('hide', k is None)
        if k is None:
            return
        c = cv.getContext('2d')
        W, H = cv.width, cv.height
        c.clearRect(0, 0, W, H)
        ps = [q for q in GUNS[k] if k != 'elite' or q[1][1] < 11]
        ext = lambda i, s: s * max(s * q[1][i] + q[2][i] / 2 for q in ps)
        x0, x1, z0, z1 = ext(0, -1), ext(0, 1), ext(2, -1), ext(2, 1)
        f = min((W - 6) / max(x1 - x0, 24), (H - 6) / max(z1 - z0, 7))
        ox, oz = W / 2 - (x0 + x1) / 2 * f, H / 2 + (z0 + z1) / 2 * f
        for kind, p, s, col, _ in sorted(ps, key=lambda q: q[2][1] / 2 - q[1][1]):
            c.fillStyle = 'rgb(%d,%d,%d)' % tuple(int(255 * min(1, .16 + v * 1.25)) for v in col)
            x, z, a, d = ox + (p[0] - s[0] / 2) * f, oz - (p[2] + s[2] / 2) * f, max(1, s[0] * f), max(1, s[2] * f)
            if kind == 'ball':
                c.beginPath()
                c.ellipse(x + a / 2, z + d / 2, a / 2, d / 2, 0, 0, 7)
                c.fill()
            else:
                c.fillRect(x, z, a, d)
                if kind != 'box' and d > 3:
                    c.fillStyle = 'rgba(255,255,255,.14)'
                    c.fillRect(x, z + d * .15, a, d * .25)

    def press(self, i):
        """A number key or a click in the buy menu."""
        page = self.shop
        if not page:
            return
        if i == 0:
            if page == 'main':
                self.toggle_shop()
                return
            self.shop = 'main'
        elif page == 'main' and i not in (6, 7):
            if i > 8:
                return
            self.shop = i
        else:
            items = ['ammo%d' % (i - 5)] if page == 'main' else WARES[self.game.me.team][page][i - 1:i]
            if not items:
                return
            why = self.game.buy(self.game.me, items[0])
            if why:
                self.told(why)
            else:
                self.toggle_shop()
                if items[0] == 'night':
                    self.say('N turns night vision on and off')
                return
        self.draw_shop()

    def told(self, s):
        self.say(s, 1.6)

    def say(self, s, secs=2.6):
        self.text('banner', s)
        self.cls('banner', 'show', True)
        self.banner_until = self.clock + secs

    # --- events from the simulation
    def heard(self, pos, reach=4200):
        me = self.cam
        dx, dy, dz = pos[0] - me[0], pos[1] - me[1], pos[2] - me[2]
        d = sqrt(dx * dx + dy * dy + dz * dz)
        v = max(0.0, 1 - d / reach) ** 2
        return v, (dx * sin(self.cam[3]) - dy * cos(self.cam[3])) / (d + 60) * .8

    def spray(self, p, n, col, count, speed, life=.5, size=5, glow=0):
        if len(self.parts) > 220:
            return
        r = random.uniform
        for _ in range(count):
            self.parts.append([p[0], p[1], p[2], (n[0] + r(-.7, .7)) * speed, (n[1] + r(-.7, .7)) * speed,
                               (n[2] + r(-.7, .7)) * speed, life * r(.5, 1), size * r(.5, 1.2), col, glow])

    def puff(self, p, n, count, speed, life, size, alpha, col=(.72, .60, .45)):
        """Drifting smoke or dust: grows, slows down and fades."""
        r = random.uniform
        if len(self.smoke) < 150:
            for _ in range(count):
                self.smoke.append([*p, *((n[i] + r(-.45, .45)) * speed for i in range(3)), 0.0, life * r(.7, 1.3), size * r(.7, 1.2), alpha, col])

    def handle(self, g):
        a, me = self.audio, g.me
        for e in g.events:
            k = e[0]
            r = e[1] if len(e) > 1 else None
            mine = r is me and g is self.game
            pos = (r.m.x, r.m.y, r.m.z) if hasattr(r, 'm') else None
            v, pan = (1.0, 0.0) if mine or pos is None else self.heard(pos)
            if g is self.demo and k != 'shot':
                continue
            if k == 'shot':
                if g is self.game:
                    a.shot(r.cur, v * (.55 if mine else .5), pan, r.cur in r.sil)
                if mine:
                    self.kick = 1.0
                c, s = cos(r.yaw), sin(r.yaw)
                o = r.eye()
                o = (o[0] + c * 34 + s * 7, o[1] + s * 34 - c * 7, o[2] - 7)
                if r.cur != 'knife':
                    self.puff(o, (c, s, .25), 2, 60, .6, 9, .22, (.75, .74, .72))
                for p, n, flesh in e[2]:
                    self.fx.append([o, p, .07])
                    if n:
                        self.spray(p, n, MUSTARD, 3, 130, .35, 1.6, 1)
                        self.puff(p, n[:3], 3, 34, .7, 13, .5)
                    elif flesh:
                        self.puff(p, (0, 0, .3), 2, 24, .5, 8, .5, (.55, .42, .33))
            elif k == 'swing':
                a.burst(.18 * v, 1800, .12, 'bandpass', 500, pan)
                if e[2]:
                    a.burst(.3 * v, 900, .08, pan=pan)
                if mine:
                    self.kick = 1.0
            elif k == 'hurt':
                foe, by = e[1], e[2]
                if by is me and foe is not me:
                    a.tone(.22, 1500 if e[4] else 950, 1100 if e[4] else 700, .09, 'square')
                    self.hit = .18
                if foe is me:
                    a.burst(.4, 500, .15)
                    self.pain = min(1.0, getattr(self, 'pain', 0) + .5)
            elif k == 'kill':
                foe, by = e[1], e[2]
                if hasattr(foe, 'last_pose') and foe is not me:
                    m = foe.m
                    self.dead.append([foe.last_pose[0], (m.x, m.y, m.z - (18 if m.ducked else 36)), foe.yaw, foe.team, foe.name, self.clock, random.uniform(-.7, .7), not m.ground])
                    self.dead = self.dead[-8:]
                self.feed = [(by, foe, e[3], e[4], self.clock + 6)] + self.feed[:4]
                self.draw_feed()
                if by is me and foe is not me:
                    a.tone(.25, 520, 520, .12, 'triangle')
                    a.tone(.25, 780, 780, .2, 'triangle', .1)
                if foe is me:
                    me.zoomed = 0
                    if self.shop:
                        self.toggle_shop()
                    self.say('Taken out by %s. Back in 3 seconds' % by.name if by is not me else 'That was your own grenade', 3)
            elif k == 'jump':
                a.burst(.12 * v, 700, .09, pan=pan)
            elif k == 'land':
                a.burst(min(.5, e[2] / 1800) * v, 420, .16, pan=pan)
                self.puff((r.m.x, r.m.y, r.m.z - 33), (0, 0, .2), 4, 60, .8, 16, .3)
            elif k == 'port':
                a.tone(.25 * v, 900, 300, .3, 'triangle', pan=pan)
                if mine:
                    self.sync()
            elif k in ('door', 'glass'):
                v, pan = self.heard(e[2], 3000)
                a.burst(.4 * v, 300 if k == 'door' else 5200, .5 if k == 'door' else .35, 'bandpass', pan=pan)
                if k == 'glass':
                    self.spray(e[2], (0, 0, .4), (.6, .8, .9), 16, 200, .8, 3)
            elif k == 'pad':
                a.tone(.3 * v, 180, 720, .35, 'triangle', pan=pan)
            elif k == 'reload':
                a.burst(.14 * v, 2600, .05, 'bandpass', pan=pan)
                if mine:
                    a.tone(.08, 420, 300, .05, 'square', r.w.reload - .15)
            elif k == 'dry' and mine:
                a.tone(.1, 900, 700, .03, 'square')
            elif k == 'pickup' and mine:
                a.tone(.2, 600, 1200, .14, 'triangle')
                self.say({'health': 'Patched up', 'ammo': 'Ammunition', 'armour': 'Kevlar', 'helmet': 'Kevlar and helmet'}.get(e[2]) or WEAPONS[e[2]].name, 1.4)
            elif k == 'buy' and mine:
                a.tone(.2, 700, 1050, .1, 'triangle')
            elif k == 'lift':
                a.burst(.4 * v, 500, 1.4, 'bandpass', 1900, pan)
                if mine:
                    self.say('Hold C to hover and step out at the gallery', 2.2)
            elif k == 'load':
                a.burst(.3 * v, 300, .12, pan=pan)
                a.tone(.12 * v, 240, 480, LOAD_TIME, 'triangle', pan=pan)
            elif k == 'cannon':
                a.burst(1.0 * v, 1300, .9, end=70, pan=pan)
                a.tone(.8 * v, 110, 32, .5, pan=pan)
                T = g.world.towers[0]
                cy, sy = cos(T['yaw']), sin(T['yaw'])
                q = (T['x'] + cy * 260, T['y'] + sy * 260, T['z1'] + 130)
                self.spray(q, (cy, sy, .2), CREAM, 24, 420, 1.1, 34)
                self.spray(q, (cy, sy, .2), MUSTARD, 10, 700, .35, 12, 1)
                if mine:
                    self.kick, self.shake = 1.0, .6
                    self.say(e[2], 1.8)
                    self.sync()
            elif k == 'gate':
                a.burst(.6 * v, 700, .8, 'bandpass', 2600, pan)
                a.tone(.25 * v, 330, 990, .4, 'triangle', pan=pan)
                if mine:
                    self.say(e[2], 1.6)
            elif k == 'marker' and mine:
                a.tone(.22, 660, 660, .1, 'triangle')
                self.say('Marker passed. Back to the tower to finish the lap', 1.8)
            elif k == 'lap':
                a.tone(.25, 660, 660, .12, 'triangle')
                a.tone(.25, 990, 990, .25, 'triangle', .1)
                b = self.cfg['race']
                if not b or e[2] < b:
                    self.cfg['race'] = round(e[2], 1)
                    self.save()
                self.say('Lap %d of %d   %.1f s%s' % (r.lap, LAPS, e[2], '. New best lap' if not b or e[2] < b else ''), 2.2)
            elif k == 'raced':
                n = e[1]
                self.finish_msg = 'You came %s in %.1f s' % ({1: 'first', 2: 'second', 3: 'third'}.get(n, '%dth' % n), e[2])
            elif k == 'switch':
                a.burst(.1 * v, 3000, .04, 'bandpass', pan=pan)
                if mine and e[2]:
                    self.say(e[2], 1.4)
            elif k == 'clang':
                a.tone(.3 * v, 1900, 1200, .18, 'triangle', pan=pan)
                self.spray((pos[0] + cos(r.yaw) * 24, pos[1] + sin(r.yaw) * 24, pos[2] + 12), (cos(r.yaw), sin(r.yaw), .2), MUSTARD, 5, 200, .3, 1.6, 1)
            elif k == 'bang':
                v, pan = self.heard(e[1], 6000)
                a.burst(1.0 * v, 5200, .35, end=600, pan=pan)
                if g.me.blind > g.t + 1.5:
                    a.tone(.12, 3100, 3000, 2.2)
                self.spray(e[1], (0, 0, .5), (1, 1, 1), 14, 420, .25, 3, 1)
                self.blast = [e[1], self.clock]
            elif k == 'smoke':
                v, pan = self.heard(e[1], 5000)
                a.burst(.5 * v, 1800, 1.6, 'bandpass', 700, pan=pan)
            elif k == 'throw':
                a.burst(.15 * v, 1200, .2, 'bandpass', 400, pan)
            elif k == 'boom':
                v, pan = self.heard(e[1], 6000)
                a.burst(1.0 * v, 900, .9, end=60, pan=pan)
                a.tone(.9 * v, 90, 30, .6, pan=pan)
                self.puff(e[1], (0, 0, .7), 14, 170, 2.6, 60, .75, (.50, .42, .33))
                self.puff(e[1], (0, 0, .3), 8, 330, 1.1, 40, .6)
                self.spray(e[1], (0, 0, .5), MUSTARD, 20, 560, .5, 3, 1)
                self.blast = [e[1], self.clock]
                self.shake = max(getattr(self, 'shake', 0), .5 * v)
            elif k == 'go':
                a.tone(.25, 880, 880, .25, 'triangle')
            elif k == 'ring':
                a.tone(.22, 660, 660, .1, 'triangle')
                a.tone(.22, 990, 990, .18, 'triangle', .08)
                self.say('Ring %d of %d   %.2f s' % (e[1], e[2], g.run_t), 1.5)
            elif k == 'finish':
                for i, f in enumerate((523, 659, 784, 1047)):
                    a.tone(.25, f, f, .3, 'triangle', i * .11)
                t, best = e[1], self.cfg['best2']
                if not best or t < best:
                    self.cfg['best2'] = round(t, 2)
                    self.save()
                medal = 'Gold' if t < 38 else 'Silver' if t < 48 else 'Bronze' if t < 70 else 'Finished'
                self.finish_msg = '%s: %.2f s%s' % (medal, t, '. New best' if not best or t < best else '')
            elif k in ('fell', 'rewind', 'spawn') and mine:
                self.sync()
                if k == 'rewind':
                    self.say('Back to your last ring. The clock keeps running', 1.8)
        g.events.clear()

    def draw_feed(self):
        self.feed = [f for f in self.feed if f[4] > self.clock]
        box = el('feed')
        box.textContent = ''
        for by, foe, how, head, _ in self.feed:
            d = document.createElement('div')
            for s, c in ((by.name, 't%d' % by.team), (how + (', headshot' if head else ''), ''), (foe.name, 't%d' % foe.team)):
                q = document.createElement('span')
                q.textContent, q.className = s, c
                d.appendChild(q)
            box.appendChild(d)

    # --- frame
    def frame(self, now):
        now, begun = float(now), performance.now()
        gap = now - self.last
        real = min(.1, max(0.0, gap / 1000))
        self.last = now
        self.clock += real
        self.rooms()
        g = self.game or self.demo
        live = self.playing or not self.game or bool(self.room)
        if live:
            self.step(g, real)
        elif self.game and self.game.over is None:
            pass
        self.draw(g, real)
        if not self.playing:
            self.ren.warm()                                     # weapon models are made while the menu is up
        self.measure(gap, performance.now() - begun)

    def step(self, g, real):
        k = self.keys
        me = g.me
        if g is self.game:
            sx, sy = self.stick
            turn = ('tl' in k) - ('tr' in k)
            if not self.playing:
                self.wheel_jump = 0
            me.yaw += turn * real * 2.6
            jump = 'jump' in k or self.wheel_jump > 0
            self.wheel_jump = max(0, self.wheel_jump - 1)
            me.m.auto_hop = bool(self.cfg['hop'])
            inp = dict(fwd=('f' in k) - ('b' in k) - (sy if abs(sy) > .3 else 0),
                       side=('r' in k) - ('l' in k) + (sx if abs(sx) > .3 else 0),
                       jump=jump, duck='duck' in k, fire=0 in self.mouse and not self.shop)
        else:
            inp = None
        self.acc += real
        n = 0
        while self.acc >= TICK and n < 12:
            m = me.m
            self.prev = (m.x, m.y, m.z)
            g.tick(inp)
            self.acc -= TICK
            n += 1
            if g.events:
                self.handle(g)
        if n == 12:
            self.acc = 0.0
        if self.shop and not g.at_dock(me):
            self.shop = False
            self.cls('shop', 'show', False)
        if g is self.game and g.over is not None and not getattr(self, 'ending', 0) and not getattr(g, 'shown', False):
            self.ending, g.shown = self.clock + 1.6, True
        if getattr(self, 'ending', 0) and self.clock > self.ending:
            self.ending = 0
            if g is self.demo:
                pass
            elif g.mode in ('run', 'laps'):
                self.pause(self.finish_msg)
            else:
                a, b = g.score
                self.pause('Drawn at %d all' % a if g.over == 2 else '%s win %d to %d' % (TEAMS[g.over], max(a, b), min(a, b)))
        if g is self.demo and g.over is not None:
            self.demo = Game(self.world, 'skirmish', 0, 7, 1)
            self.demo.me.bot = True

    def draw(self, g, dt):
        ren, me, m = self.ren, g.me, g.me.m
        f = self.acc / TICK if self.playing or self.room else 1.0
        p = self.prev
        if abs(p[0] - m.x) + abs(p[1] - m.y) + abs(p[2] - m.z) > 120:
            p = (m.x, m.y, m.z)
        if g is self.demo:                                  # menu: slow orbit above the town
            a = self.clock * .035 + 2.2
            eye = (cos(a) * 980, sin(a) * 640, 455 + sin(self.clock * .13) * 30)
            yaw, pitch, fov, roll = atan2(-eye[1], -eye[0]) + .42, -.27, 84, 0.0
        else:
            want = 12 if m.ducked else 28
            self.eye_h = getattr(self, 'eye_h', 28.0) + (want - getattr(self, 'eye_h', 28.0)) * min(1, dt * 18)
            eye = tuple(p[i] + (q - p[i]) * f for i, q in enumerate((m.x, m.y, m.z)))
            eye = (eye[0], eye[1], eye[2] + self.eye_h - (0 if me.alive else 40))
            yaw, pitch = me.yaw, max(-1.55, min(1.55, me.pitch + me.punch))
            if me.load:
                eye = (m.x, m.y, m.z + 46)
            fov = me.w.zoom[me.zoomed - 1] if me.zoomed else self.cfg['fov']
            lean = 0.0
            if m.surf > 0:
                lean = .035 * (1 if m.vx * sin(yaw) - m.vy * cos(yaw) > 0 else -1) * min(1, m.speed() / 900)
            self.roll += (lean - self.roll) * min(1, dt * 6)
            roll = self.roll if me.alive else .5
        self.cam = (*eye, yaw)
        t = g.t
        self.shake = max(0.0, getattr(self, 'shake', 0) - dt)
        if self.shake:
            pitch += sin(self.clock * 71) * self.shake * .02
            yaw += sin(self.clock * 57) * self.shake * .02
        if g is self.game and me.alive:
            ren.rider(me, t, me.cur, True)                     # own body is only seen as a shadow
        for r in g.riders:
            if r.alive and not (r is me and g is self.game):
                d2 = (r.m.x - eye[0]) ** 2 + (r.m.y - eye[1]) ** 2
                ahead = (r.m.x - eye[0]) * cos(yaw) + (r.m.y - eye[1]) * sin(yaw)
                if d2 < 9000 ** 2 and ahead > -500:
                    ren.rider(r, t, r.cur)
        for q in self.dead[:]:                                 # the fallen stay a while
            age = self.clock - q[5]
            if age > 9:
                self.dead.remove(q)
                continue
            if q[7]:
                f0 = self.world.col.trace(*q[1], q[1][0], q[1][1], q[1][2] - 900 * dt - 2)
                q[1] = (q[1][0], q[1][1], q[1][2] - (900 * dt + 2) * f0[0])
                q[0] = array('f', q[0])
                for b in range(16):
                    q[0][b * 12 + 11] -= (900 * dt + 2) * f0[0]
                q[7] = f0[0] >= 1 and q[1][2] > self.world.kill_z
            ren.fallen(q[3], soldier.fall(q[0], q[1], q[2], min(1, age * 1.9), q[6]), q[4], q[1])
        if g.own:
            for q in g.world.moving:                           # doors that moved, glass that broke
                now = (q.gone, q.swing, q.origin)
                if self.seen.get(q, (False, 0.0, q.home)) != now:
                    self.seen[q] = now
                    ren.patch(q.span[0], g.world.look(q))
        self.cls('wet', 'show', g.own and g is self.game and g.world.wet(*eye))
        self.weather(eye, dt)
        self.props(g, dt, t)
        gun = None
        if g is self.game and me.alive and not (me.zoomed and len(me.w.zoom) > 1) and not me.load:
            gun = self.viewmodel
        self.kick = max(0.0, self.kick - dt * 8)
        ren.frame(eye, yaw, pitch, roll, fov, self.clock, gun)
        if g is self.game:
            self.hud(g, dt)

    def weather(self, eye, dt):
        """Blowing dust, gun smoke and circling birds; also how bright it is where you stand."""
        ren, c = self.ren, self.clock
        ren.clock = c
        for q in self.smoke[:]:
            q[6] += dt
            k = q[6] / q[7]
            if k >= 1:
                self.smoke.remove(q)
                continue
            d = 1 - min(.9, 2.6 * dt)
            for i in range(3):
                q[i] += q[3 + i] * dt
                q[3 + i] *= d
            q[0] += 14 * dt
            q[2] += 9 * dt
            ren.puff_at(q[0], q[1], q[2], q[8] * (.5 + 1.6 * sqrt(k)), q[10], q[9] * (1 - k) ** 1.4)
        g = self.game or self.demo
        for (x, y, z), end in g.smokes:                          # smoke grenades: a thick, slowly turning cloud
            left = end - g.t
            if left > 0:
                grow, thin = min(1, (16 - left) / 1.2), min(1, left / 3)
                for i in range(20):
                    a, h = i * 2.4 + c * .05, (i * 37 % 20) / 20
                    d = 105 * grow * sqrt((i + .5) / 20)
                    ren.puff_at(x + cos(a) * d, y + sin(a) * d, z - 34 + 130 * h * grow, 70 + 45 * grow, (.62, .63, .64), .9 * thin)
        if self.blast and c - self.blast[1] < .22:
            k = 1 - (c - self.blast[1]) / .22
            ren.lights.append((*self.blast[0][:2], self.blast[0][2] + 30, 900, (22 * k, 13 * k, 5 * k)))
        if not ren.desert:
            ren.shade, ren.ex = 1.0, .8 * (2.4 if self.nvg else 1)
            return
        T = self.world.col.trace
        self.beat = (getattr(self, 'beat', -1) + 1) % 6           # one ray a frame is plenty
        dx, dy = ((0, 0), (170, 0), (-170, 0), (0, 170), (0, -170), (90, 90))[self.beat]
        hits = self.__dict__.setdefault('roof', [1.0] * 6)
        hits[self.beat] = 1.0 if T(*eye, eye[0] + dx, eye[1] + dy, eye[2] + 420, 2)[0] >= 1 else 0.0
        want = .25 + .75 * sum(hits) / 6
        ren.shade += (want - ren.shade) * min(1, dt * 5)
        ren.ex = (.80 + (1 - ren.shade) * 1.25) * (2.4 if self.nvg else 1)                    # eyes adapt indoors
        for i in range(7):
            a = c * (.16 + i * .013) + i * 1.7
            r = 900 + i * 170
            o = (cos(a) * r, sin(a) * r * .8, 760 + i * 45 + sin(c * .5 + i) * 30)
            f, l = (-sin(a), cos(a), 0), (-cos(a), -sin(a), 0)
            w = sin(c * (5 + i * .4) + i) * .7 * (1 if sin(c * .4 + i) > -.2 else .15)
            ren.box(o, f, l, (0, 0, 1), (0, 0, 0), (11, 3.4, 3), (.10, .09, .09), .2, 'ball')
            for s in (-1, 1):
                L = (l[0] * cos(w) * s, l[1] * cos(w) * s, sin(w))
                ren.box(o, f, L, (0, 0, 1), (1, 6.5, 0), (6, 13, .7), (.13, .12, .11), .2)

    def props(self, g, dt, t):
        ren = self.ren
        X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
        if g.mode == 'skirmish':
            c, s = cos(t * 1.5), sin(t * 1.5)
            for kind, p, ready in self.world.pickups:
                if t < ready:
                    continue
                o = (p[0], p[1], p[2] + sin(t * 2 + p[0]) * 5)
                F, L = (c, s, 0), (-s, c, 0)
                if kind in GUNS:
                    ren.gun(o, F, L, Z, kind, 1.4, (-15, 0, 0))
                elif kind == 'health':
                    ren.box(o, F, L, Z, (0, 0, 0), (30, 15, 23), CREAM, .2)
                    ren.box(o, F, L, Z, (0, 0, 13), (12, 3, 3), DARKWOOD, .2)
                    ren.box(o, F, L, Z, (0, 0, 0), (12, 16, 12), (.16, .42, .26), .2, 'ball')
                    ren.box(o, F, L, Z, (0, 0, 0), (30.6, 15.6, 3), (.16, .42, .26), .2)
                elif kind == 'ammo':
                    ren.box(o, F, L, Z, (0, 0, -3), (30, 17, 17), (.20, .26, .20), .1)
                    ren.box(o, F, L, Z, (0, 0, 5), (31, 18, 3), (.14, .18, .14), .1)
                    for i in (-9, 0, 9):
                        ren.box(o, Z, L, F, (12, 0, -i), (15, 5, 5), BRASS, .1, 'cyl')
                else:
                    ren.box(o, F, L, Z, (0, 0, 0), (13, 24, 28), SLATE, .1, 'ball')
                    ren.box(o, F, L, Z, (3, 0, 1), (10, 15, 17), BRASS, .1, 'ball')
        for T in self.world.towers:
            ren.cannon(T, t, 0)
            for i in range(26):                              # streaks of rising wind
                h = (t * 900 + i * 397.7) % (T['z1'] - T['z0'])
                a = i * 2.4 + t * 1.3
                w = 60 + (i * 37) % 110
                ren.box((T['x'] + cos(a) * w, T['y'] + sin(a) * w, T['z0'] + h), X, Y, Z, (0, 0, 0), (1.3, 1.3, 90), (.45, .62, .66), 1)
        for q in g.pots:
            a = t * 9
            ren.gun(q[0], (cos(a), 0, sin(a)), Y, (-sin(a), 0, cos(a)), q[4], 1.3, (-4, 0, 0))
        for q in self.fx[:]:
            o, p, life = q
            d = [p[i] - o[i] for i in range(3)]
            ln = sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1
            F = tuple(c / ln for c in d)
            k = hypot(F[0], F[1]) or 1
            L = (-F[1] / k, F[0] / k, 0)
            U = (F[1] * L[2] - F[2] * L[1], F[2] * L[0] - F[0] * L[2], F[0] * L[1] - F[1] * L[0])
            seg = min(ln, 500)
            at = (ln - seg) * (1 - life / .07) + seg / 2
            ren.box(o, F, L, U, (at, 0, 0), (seg, 1.3, 1.3), (1, .72, .38), 1, 'cyl')
            q[2] -= dt
            if q[2] <= 0:
                self.fx.remove(q)
        keep = []
        for q in self.parts:
            q[6] -= dt
            if q[6] > 0:
                q[5] -= 500 * dt
                q[0] += q[3] * dt; q[1] += q[4] * dt; q[2] += q[5] * dt
                z = q[7] * min(1, q[6] * 4)
                ren.ball(q, z, q[8], q[9])
                keep.append(q)
        self.parts = keep

    def viewmodel(self, eye, F, L, U):
        me = self.game.me
        m, ren = me.m, self.ren
        t = self.game.t
        sp = m.speed() if m.ground else 0
        self.bob += sp * .0004
        self.steps += sp * .00042
        if self.steps > 1:                                       # footfalls
            self.steps = 0.0
            self.audio.burst(.07, 900, .07, 'bandpass', 380)
            if ren.desert:
                self.puff((m.x, m.y, m.z - 34), (0, 0, .15), 1, 22, .9, 10, .16)
        bx, bz = sin(self.bob * 9) * min(1, sp / 250) * .5, abs(cos(self.bob * 9)) * min(1, sp / 250) * .4
        k = self.kick
        dip = 0.0
        if me.reload_at:
            q = 1 - (me.reload_at - t) / me.w.reload
            dip = sin(max(0, min(1, q)) * pi)
        a = k * .10 - dip * .7
        if me.cur == 'knife':
            a = -k * .55
        c, s = cos(a), sin(a)
        F2 = tuple(F[i] * c + U[i] * s for i in range(3))
        U2 = tuple(U[i] * c - F[i] * s for i in range(3))
        fwd = 21 - k * 2.2 + (k * 10 if me.cur == 'knife' else 0)
        o = [eye[i] + F[i] * fwd + L[i] * (-7.4 + bx) + U[i] * (-6.9 - bz - dip * 6) for i in range(3)]
        z = .56
        ren.gun(o, F2, L, U2, model(me, me.cur), z)
        if me.up:
            ren.shield(eye, F, L, U, (17, 3.5, -9.5), .62)
        ren.mine = (me.team, soldier.arms(o, F2, L, U2, me.cur, z, 0, dip), ren.TONES[1])
        if me.flash > t - .035 and me.cur != 'knife' and me.cur not in me.sil:
            n = MUZZLE[model(me, me.cur)] * z
            ren.box(o, F2, L, U2, (n + 3, 0, .5), (7, 2.6, 2.6), (1, .75, .38), 1, 'ball')
            ren.lights.append((eye[0] + F[0] * 50, eye[1] + F[1] * 50, eye[2] + F[2] * 50, 420, (6, 3.8, 1.6)))

    def hud(self, g, dt):
        me, m = g.me, g.me.m
        sp = m.speed()
        self.audio.rush(sqrt(sp * sp + m.vz * m.vz) if me.alive and self.playing else 0, m.surf > 0 and self.playing)
        self.text('speed', int(round(sp / 5) * 5))
        el('speedbar').style.transform = 'scaleX(%.3f)' % min(1, sp / 2400)
        fight = g.mode == 'skirmish'
        self.cls('hud', 'fight', fight)
        self.text('hp', max(0, int(me.hp + .99)))
        self.text('ar', '%d%s' % (me.armour, '+' if me.helmet and me.armour > 0 else ''))
        a = me.guns.get(me.cur, (0, 0))
        self.text('ammo', 'Reloading' if me.reload_at else '' if me.w.slot == 3 else str(a[0]) if me.w.slot == 4 else '%d / %d' % tuple(a))
        self.text('gun', me.w.name)
        self.text('pots', sum(me.guns[k][0] for k in NADES if k in me.guns))
        self.text('cash', '$%d' % me.cash)
        if fight:
            left = max(0, int(g.left))
            self.text('clock', '%d:%02d' % divmod(left, 60))
            self.text('s0', g.score[0])
            self.text('s1', g.score[1])
        else:
            self.text('clock', '%.2f' % (g.run_t or 0) if g.mode == 'run' else 'Free surf' if g.mode == 'free' else
                      str(3 - int(g.t)) if g.t < 3 else 'Lap %d/%d   %.1f' % (min(LAPS, me.lap + 1), LAPS, g.lap_t))
        self.cls('place', 'hide', g.mode != 'laps')
        if g.mode == 'laps' and getattr(self, 'tickn', 0) % 12 == 0:
            self.text('place', 'Place %d of %d' % (g.place(), len(g.riders)))
        self.cls('aim', 'show', bool(me.load))
        if me.load:
            T = me.load[0]
            self.text('aim', 'Cannon aimed at: ' + T['targets'][me.aim_at][0])
        scoped = bool(me.zoomed) and len(me.w.zoom) > 1
        self.cls('scope', 'show', scoped)
        self.cls('cross', 'hide', scoped or not me.alive or len(me.w.zoom) > 1)
        self.text_style('blind', 'opacity', '%.2f' % max(0, min(1, (me.blind - g.t) / 1.6)) if me.alive else '0')
        self.nvg = self.nvg and me.night
        self.cls('nvg', 'show', self.nvg)
        self.hit = max(0.0, getattr(self, 'hit', 0) - dt)
        self.cls('cross', 'hit', self.hit > 0)
        self.pain = max(0.0, getattr(self, 'pain', 0) - dt * 1.6)
        self.text_style('pain', 'opacity', '%.2f' % self.pain)
        if getattr(self, 'banner_until', 0) < self.clock:
            self.cls('banner', 'show', False)
        self.cls('dock', 'show', fight and not self.shop and g.at_dock(me))
        self.tickn = getattr(self, 'tickn', 0) + 1
        if self.tickn % 6 == 0:
            if self.feed and self.feed[-1][4] < self.clock:
                self.draw_feed()
            self.radar(g)
            if self.room:                                       # the name of whoever is under the crosshair
                o, d = me.eye(), view_dir(me.yaw, me.pitch)
                dist, r, _ = g.ray_rider(o, d, 5000, me)
                seen = r and g.world.col.trace(*o, *(o[i] + d[i] * dist for i in range(3)), 2)[0] > .99
                self.text('who', r.name if seen else '')
            if self.cache.get(('board', 'show')):
                self.board(g)

    def text_style(self, i, prop, v):
        if self.cache.get((i, prop)) != v:
            self.cache[(i, prop)] = v
            el(i).style.setProperty(prop, v)

    def board(self, g):
        rows = sorted((r for r in g.riders if not r.ghost), key=lambda r: (-r.kills, r.deaths))
        s = tuple((r.name, r.team, r.kills, r.deaths, r.alive) for r in rows)
        if self.cache.get('rows') == s:
            return
        self.cache['rows'] = s
        b = el('rows')
        b.textContent = ''
        for name, team, k, d, alive in s:
            tr = document.createElement('tr')
            tr.className = 't%d%s' % (team, '' if alive else ' dead')
            for v in (name, TEAMS[team], k, d):
                td = document.createElement('td')
                td.textContent = str(v)
                tr.appendChild(td)
            b.appendChild(tr)

    def chart(self, world, k):
        if getattr(self, 'charted', (None,))[0] is not world:
            flat = getattr(world, 'outline', ())
            pts = [q for p in flat for q in p] + [p for rp in world.ramps for p in rp.path] + [q for a, b, c, d in getattr(world, 'plan', ()) for q in ((a, b), (c, d))] + \
                [(T['x'] + s * 1200, T['y'] + s * 1200) for T in world.towers[:1] for s in (-1, 1)]
            x0, y0 = min(p[0] for p in pts) * k - 4, min(p[1] for p in pts) * k - 4
            cv = document.createElement('canvas')
            cv.width, cv.height = (int(max(p[i] for p in pts) * k - o + 8) for i, o in ((0, x0), (1, y0)))
            c = cv.getContext('2d')
            c.translate(-x0, -y0)
            c.lineWidth, c.strokeStyle, c.fillStyle = 5, 'rgba(244,232,205,.55)', 'rgba(244,232,205,.55)'
            for rp in world.ramps:
                c.beginPath()
                for i, p in enumerate(rp.path[::3] + rp.path[-1:]):
                    (c.lineTo if i else c.moveTo)(p[0] * k, p[1] * k)
                c.stroke()
            for T in world.towers[:1]:
                c.beginPath()
                c.arc(T['x'] * k, T['y'] * k, 1200 * k, 0, 7)
                c.fill()
            for a, b, x1, y1 in getattr(world, 'plan', ()):
                c.fillRect(a * k, b * k, (x1 - a) * k, (y1 - b) * k)
            c.fillStyle = 'rgba(244,232,205,.4)'
            for p in flat:
                c.beginPath()
                for i, q in enumerate(p):
                    (c.lineTo if i else c.moveTo)(q[0] * k, q[1] * k)
                c.fill()
            self.charted = (world, cv, x0, y0)
        return self.charted[1:]

    def radar(self, g):
        cv = el('radar')
        c = cv.getContext('2d')
        me, R, k = g.me, 75, 75 / (1300 if g.world.towers == [] and not g.own else 2600 if g.own else 3400)
        c.clearRect(0, 0, 150, 150)
        cs, sn = cos(me.yaw), sin(me.yaw)

        def at(x, y):
            dx, dy = x - me.m.x, y - me.m.y
            return R + (dx * sn - dy * cs) * k, R - (dx * cs + dy * sn) * k
        pic, x0, y0 = self.chart(g.world, k)                     # the ground plan is painted once, then only turned
        c.save()
        c.translate(R, R)
        c.transform(sn, -cs, -cs, -sn, 0, 0)
        c.drawImage(pic, x0 - me.m.x * k, y0 - me.m.y * k)
        c.restore()
        for r in g.riders:
            if r.alive and r is not me and (r.team == me.team or g.t - r.flash < 1.5):
                x, y = at(r.m.x, r.m.y)
                c.fillStyle = ('#ff7a5c', '#3fd0c9')[r.team]
                c.beginPath()
                c.arc(max(6, min(144, x)), max(6, min(144, y)), 4.5, 0, 7)
                c.fill()
        c.fillStyle = '#fff'
        c.beginPath()
        c.moveTo(75, 66); c.lineTo(81, 82); c.lineTo(69, 82)
        c.fill()


app = None


def main():
    global app
    app = App()

    def loop(now):
        try:
            app.frame(now)
        except Exception:
            app.crash()
            return
        window.requestAnimationFrame(proxy)
    proxy = create_proxy(loop)
    window.requestAnimationFrame(proxy)
    return app


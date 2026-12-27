"""All sound is synthesised with Web Audio; there are no samples."""
import random
from array import array
from arsenal import WEAPONS


class Audio:
    def __init__(self):
        self.ctx, self.vol = None, .6

    def start(self):
        if self.ctx:
            self.ctx.resume()
            return
        try:
            from js import AudioContext
            ctx = AudioContext.new()
        except Exception:
            return
        self.ctx = ctx
        self.out = ctx.createGain()
        self.out.gain.value = self.vol
        comp = ctx.createDynamicsCompressor()
        self.out.connect(comp)
        comp.connect(ctx.destination)
        n = int(ctx.sampleRate)
        self.noise = ctx.createBuffer(1, n, ctx.sampleRate)
        rnd = random.Random(1).random
        self.noise.getChannelData(0).assign(array('f', [rnd() * 2 - 1 for _ in range(n)]))
        self.wind, self.wind_f = self._loop('bandpass', 400, .6)
        self.slide, self.slide_f = self._loop('bandpass', 1900, 1.6)

    def _loop(self, kind, freq, q):
        c = self.ctx
        s, f, g = c.createBufferSource(), c.createBiquadFilter(), c.createGain()
        s.buffer, s.loop = self.noise, True
        f.type, f.frequency.value, f.Q.value, g.gain.value = kind, freq, q, 0
        s.connect(f); f.connect(g); g.connect(self.out)
        s.start()
        return g.gain, f.frequency

    def volume(self, v):
        self.vol = v
        if self.ctx:
            self.out.gain.value = v

    def rush(self, speed, surf):
        if self.ctx:
            t = self.ctx.currentTime
            k = min(1.0, speed / 2000)
            self.wind.setTargetAtTime(k * k * .5, t, .08)
            self.wind_f.setTargetAtTime(250 + 900 * k, t, .1)
            self.slide.setTargetAtTime((.05 + .16 * k) if surf else 0, t, .03)
            self.slide_f.setTargetAtTime(1100 + 1700 * k, t, .05)

    def burst(self, vol, freq, dur, kind='lowpass', end=None, pan=0.0):
        """Filtered noise with a falling envelope."""
        if not self.ctx or vol < .004:
            return
        c, t = self.ctx, self.ctx.currentTime
        s, f, g = c.createBufferSource(), c.createBiquadFilter(), c.createGain()
        s.buffer = self.noise
        f.type = kind
        f.frequency.setValueAtTime(freq, t)
        f.frequency.exponentialRampToValueAtTime(end or freq * .25, t + dur)
        g.gain.setValueAtTime(vol, t)
        g.gain.exponentialRampToValueAtTime(.0005, t + dur)
        s.connect(f); f.connect(g)
        self._pan(g, pan)
        s.start(t, random.random() * .5, dur + .02)

    def tone(self, vol, f0, f1, dur, kind='sine', delay=0.0, pan=0.0):
        if not self.ctx or vol < .004:
            return
        c, t = self.ctx, self.ctx.currentTime + delay
        o, g = c.createOscillator(), c.createGain()
        o.type = kind
        o.frequency.setValueAtTime(f0, t)
        o.frequency.exponentialRampToValueAtTime(f1, t + dur)
        g.gain.setValueAtTime(vol, t)
        g.gain.exponentialRampToValueAtTime(.0005, t + dur)
        o.connect(g)
        self._pan(g, pan)
        o.start(t)
        o.stop(t + dur + .02)

    def _pan(self, node, pan):
        if pan:
            p = self.ctx.createStereoPanner()
            p.pan.value = max(-1.0, min(1.0, pan))
            node.connect(p)
            p.connect(self.out)
        else:
            node.connect(self.out)

    def shot(self, wid, v=1.0, pan=0.0, quiet=False):
        f, d, low, k = WEAPONS[wid].noise
        if quiet:
            f, d, k = 1500, .08, .16
        self.burst(k * v, f, d, pan=pan)
        self.tone(k * v * (.3 if quiet else .8), low, low * .35, d * .7, 'triangle', pan=pan)

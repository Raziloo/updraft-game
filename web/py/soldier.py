"""Original soldiers at true human size (1 unit = 1 inch: 5 ft 11 in to the crown, 16 in across the shoulders).
One smooth skinned mesh per team, built from code, and a pose solver that plants the feet and
puts both hands on the weapon."""
from array import array
from math import sin, cos, pi, sqrt, atan2, hypot, exp

CLOTH, WEB, SKIN, METAL, HIDE, GLASS, EYE = 14, 15, 16, 11, 12, 13, 17
PELVIS, SPINE, CHEST, HEAD, THIGH, SHIN, FOOT, UPPER, FORE, HAND = 0, 1, 2, 3, 4, 5, 6, 10, 11, 12
# joints in the rest pose; right-hand limbs follow at +3
BIND = [(0, 0, 38), (0, 0, 44), (0, 0, 50), (0, 0, 60.5),
        (0, 3.9, 36.5), (0, 3.9, 20), (0, 3.9, 3.8), (0, -3.9, 36.5), (0, -3.9, 20), (0, -3.9, 3.8),
        (0, 7.6, 56.6), (0, 7.6, 45.2), (0, 7.6, 35.0), (0, -7.6, 56.6), (0, -7.6, 45.2), (0, -7.6, 35.0)]
KIT = (  # cloth, cloth detail, webbing, boots, team accent
    ((.50, .42, .30), (.36, .25, .17), (.33, .27, .19), (.26, .17, .11), (.62, .17, .10)),
    ((.33, .38, .37), (.17, .23, .25), (.18, .21, .20), (.10, .10, .10), (.04, .36, .39)))
FLESH = (.80, .56, .43)


def unit(v):
    k = sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / k, v[1] / k, v[2] / k)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def smooth(a, b, x):
    k = max(0.0, min(1.0, (x - a) / (b - a)))
    return k * k * (3 - 2 * k)


class Skin:
    """Indexed mesh: position 3, normal 3, colour 3, material, bone, bone, weight of the second bone."""

    def __init__(self):
        self.v, self.i = array('f'), array('H')

    def grid(self, P, nu, nv, mat, col, bone, wrap=True):
        base = len(self.v) // 13
        pts = [[P(i / nu, j / nv) for i in range(nu + 1)] for j in range(nv + 1)]
        for j in range(nv + 1):
            a, b = pts[max(0, j - 1)], pts[min(nv, j + 1)]
            for i in range(nu + 1):
                p = pts[j][i]
                l, r = (pts[j][(i - 1) % nu], pts[j][(i + 1) % nu]) if wrap else (pts[j][max(0, i - 1)], pts[j][min(nu, i + 1)])
                n = cross([r[k] - l[k] for k in range(3)], [b[i][k] - a[i][k] for k in range(3)])
                if n[0] * n[0] + n[1] * n[1] + n[2] * n[2] < 1e-9:       # pole
                    q = [sum(c) / len(c) for c in zip(*pts[1 if j == 0 else nv - 1 if j == nv else j])]
                    n = [p[k] - q[k] for k in range(3)]
                n = unit(n)
                c = col(p) if callable(col) else col
                b0, b1, w = bone(p) if callable(bone) else (bone, bone, 0)
                self.v.extend((*p, *n, *c, mat(p) if callable(mat) else mat, b0, b1, w))
        for j in range(nv):
            for i in range(nu):
                a = base + j * (nu + 1) + i
                self.i.extend((a, a + 1, a + nu + 2, a, a + nu + 2, a + nu + 1))

    def tube(self, rings, mat, col, bone, sides=16, n=2.0, wrinkle=0.0):
        """Loft upward through (x, y, z, rx, ry) rings, smoothly interpolated and closed at both ends."""
        R = [(*rings[0][:3], .01, .01)] + rings + [(*rings[-1][:3], .01, .01)]
        M = len(R) - 1

        def P(u, v):
            q = v * M * 3
            j, f = min(M - 1, int(q // 3)), 0
            f = q / 3 - j
            a, b, c, d = R[max(0, j - 1)], R[j], R[j + 1], R[min(M, j + 2)]
            if j in (0, M - 1):
                e = [p + (s - p) * f for p, s in zip(b, c)]
            else:
                a = b if j == 1 else a
                d = c if j == M - 2 else d
                e = [.5 * (2 * q1 + (r - p) * f + (2 * p - 5 * q1 + 4 * r - s) * f * f + (3 * q1 - p - 3 * r + s) * f ** 3) for p, q1, r, s in zip(a, b, c, d)]
            t = 2 * pi * u
            c, s = cos(t), sin(t)
            c, s = (abs(c) ** (2 / n) * (1 if c > 0 else -1), abs(s) ** (2 / n) * (1 if s > 0 else -1)) if n != 2 else (c, s)
            k = 1 + wrinkle * sin(e[2] * 2.1 + 2.3 * sin(t + e[2] * .3)) * sin(t * 2 + e[2] * .7)
            return (e[0] + c * e[3] * k, e[1] + s * e[4] * k, e[2])
        self.grid(P, sides, M * 3, mat, col, bone)

    def blob(self, c, h, mat, col, bone, n=2.0, nu=16, nv=10, turn=0.0):
        """Ellipsoid, or a soft-edged box as n grows."""
        g = lambda x: abs(x) ** (2 / n) * (1 if x > 0 else -1)
        ct, st = cos(turn), sin(turn)

        def P(u, v):
            a, b = 2 * pi * u, pi * v - pi / 2
            x, y, z = g(cos(b)) * g(cos(a)) * h[0], g(cos(b)) * g(sin(a)) * h[1], g(sin(b)) * h[2]
            return (c[0] + x * ct - y * st, c[1] + x * st + y * ct, c[2] + z)
        self.grid(P, nu, nv, mat, col, bone)

    def path(self, pts, r, mat, col, bone, sides=8):
        """Round tube along a polyline, with rounded ends."""
        ds = [unit([b[k] - a[k] for k in range(3)]) for a, b in zip(pts, pts[1:])]
        fr = []
        rr = r if isinstance(r, (list, tuple)) else [r] * len(pts)
        for j, p in enumerate(pts):
            d = unit([ds[max(0, j - 1)][k] + ds[min(len(ds) - 1, j)][k] for k in range(3)])
            e = unit(cross(d, (0, .13, .99) if abs(d[2]) < .8 else (.99, .13, 0)))
            fr.append((p, rr[j], e, cross(d, e)))
        a, b = fr[0], fr[-1]
        cap = lambda f, d, s: [((f[0][0] + d[0] * f[1] * s * h, f[0][1] + d[1] * f[1] * s * h, f[0][2] + d[2] * f[1] * s * h), f[1] * q, f[2], f[3]) for h, q in ((.95, .05), (.6, .8))]
        fr = cap(a, ds[0], -1) + fr + cap(b, ds[-1], 1)[::-1]

        def P(u, v):
            p, k, e, g = fr[round(v * (len(fr) - 1))]
            c, s = cos(2 * pi * u) * k, sin(2 * pi * u) * k
            return tuple(p[i] + e[i] * c + g[i] * s for i in range(3))
        self.grid(P, sides, len(fr) - 1, mat, col, bone)


def _head(m, team, kit):
    z0 = 65.8                                             # eye line
    G = lambda y, z, cy, cz, sy, sz: exp(-((y - cy) / sy) ** 2 - ((z - cz) / sz) ** 2)

    def P(u, v):
        a, b = 2 * pi * u - pi, pi * v - pi / 2             # rows and columns crowd toward the face
        a, b = a - .78 * sin(a), b - .22 * sin(2 * b + .35)
        c, s = cos(a), sin(a)
        x, y, z = cos(b) * c, cos(b) * s, sin(b)
        low = smooth(.15, -1, z)
        X = x * (3.9 if x > 0 else 4.1) * (1 - .10 * low * (x < 0))
        Y = y * (3.05 - .75 * low ** 1.2)
        Z = z * 4.7
        front = smooth(.1, .75, x)
        d = 0.0
        ay = abs(Y)
        d += .92 * G(Y, Z, 0, -1.30, .30, .42) + .62 * G(Y, Z, 0, -.70, .24, .75) + .30 * G(Y, Z, 0, .25, .24, .7)     # nose: tip, ridge, bridge
        d += .40 * G(ay, Z, .44, -1.45, .20, .26) - .22 * G(ay, Z, .34, -1.78, .16, .10)              # nostrils
        d += .34 * G(ay, Z, 1.15, .78, 1.0, .26)                                                        # brow
        d -= .42 * G(ay, Z, 1.22, .10, .62, .36)                                                        # eye sockets
        d += .26 * G(ay, Z, 1.80, -.95, .7, .6) - .20 * G(ay, Z, 1.75, -2.3, .6, .7)                    # cheekbones, cheeks
        d -= .10 * G(Y, Z, 0, -1.95, .14, .18)                                                          # philtrum
        d += .30 * G(Y, Z, 0, -2.28, .80, .15) + .34 * G(Y, Z, 0, -2.70, .66, .17)                      # lips
        d -= .20 * G(Y, Z, 0, -2.47, .95, .055) + .14 * G(Y, Z, 0, -3.10, .8, .16)
        d += .52 * G(Y, Z, 0, -3.80, .85, .50)                                                          # chin
        return (X + d * front + .35 - .25 * low, Y, z0 + .15 + Z)

    def tone(p):
        x, y, z = p[0], abs(p[1]), p[2] - z0 - .15
        c = FLESH
        k = lambda q, w: tuple(a + (b - a) * w for a, b in zip(c, q))
        if x > 1.5:
            c = k((.68, .34, .29), .75 * G(p[1], z, 0, -2.49, .85, .27))
            c = k((.36, .16, .14), .8 * G(p[1], z, 0, -2.47, .85, .05) + .7 * G(y, z, .32, -1.72, .13, .09))
            c = k((.82, .44, .34), .35 * G(p[1], z, 0, -1.4, .7, .5) + .25 * G(y, z, 1.9, -1.2, .7, .7))
            c = k((.15, .09, .06), .9 * G(y, z, 1.25, .86, .72, .13))
            c = k((.38, .24, .19), .5 * G(y, z, 1.28, .1, .8, .36))
        beard = smooth(-1.7, -2.6, z) * smooth(-.6, 1.2, x) * (1 - G(p[1], z, 0, -2.49, .9, .26))
        c = k((.30, .21, .16), beard * (.62 if team == 0 else .32))
        if z > 1.9 or (x < .3 and z > -1.6):
            c = k((.13, .08, .05), .92)                    # hair
        return c
    m.grid(P, 88, 84, SKIN, tone, lambda p: (HEAD, HEAD, 0))
    for s in (-1, 1):
        m.blob((3.10, s * 1.22, z0 + .24), (.50, .50, .40), EYE, lambda p, s=s: (.03, .02, .02) if hypot(p[1] - s * 1.2, p[2] - z0 - .22) < .10 else (.16, .09, .05) if hypot(p[1] - s * 1.2, p[2] - z0 - .22) < .22 else (.74, .70, .66), HEAD, nu=26, nv=22)
        m.path([(3.42, s * .66, z0 + .22), (3.62, s * 1.0, z0 + .43), (3.56, s * 1.5, z0 + .41), (3.24, s * 1.88, z0 + .20)], .13, SKIN, (.60, .39, .30), HEAD, 8)
        m.path([(3.42, s * .70, z0 + .12), (3.54, s * 1.1, z0 - .02), (3.44, s * 1.5, z0 - .01), (3.24, s * 1.86, z0 + .14)], .10, SKIN, (.66, .43, .34), HEAD, 8)
        m.blob((-.1, s * 3.05, z0 - .5), (.75, .32, 1.25), SKIN, (.78, .50, .39), HEAD, 2.4, 12, 8, s * .35)
    # neck
    m.tube([(-.4, 0, 57.5, 2.9, 3.3), (-.3, 0, 59.5, 2.45, 2.6), (.1, 0, 61.5, 2.35, 2.45), (.2, 0, 63.5, 2.5, 2.4)], SKIN, FLESH, lambda p: (CHEST, HEAD, smooth(58, 62, p[2])), 18)
    cl, dt, web, boot, acc = kit

    def lens(z1, z2, r, reach, dip):
        """Wrap-round eyewear hugging the face, notched over the nose."""
        def Q(u, v):
            a = (u - .5) * reach
            o = v if v < .5 else 1 - v
            e = r + (.10 if v < .5 else 0)
            lo = z1 + dip * exp(-(sin(a) * 3.2 / .5) ** 2) + .25 * abs(a) ** 2
            q = 2 * o if v < .5 else 2 * o
            zz = lo + (z2 - lo) * q
            return (cos(a) * (e + .55) * (1 - .02 * (q - .5) ** 2) - .15, sin(a) * (e - .85), zz)
        return Q
    if team == 0:                                          # field cap, ear defenders, neckerchief
        m.tube([(-.1, 0, 67.2, 4.55, 3.55), (-.15, 0, 68.5, 4.5, 3.5), (-.1, 0, 70.0, 4.35, 3.4), (.2, 0, 70.9, 3.7, 2.9)], CLOTH, cl, HEAD, 26, 2.3)
        m.tube([(-.1, 0, 66.8, 4.62, 3.62), (-.1, 0, 67.4, 4.68, 3.68), (-.1, 0, 67.9, 4.6, 3.6)], WEB, web, HEAD, 26, 2.3)

        def brim(u, v):
            a = (u - .5) * 2.5
            r = 1 if v < .5 else 0
            k = 4.4 + 2.9 * (cos(a) ** .8 if cos(a) > 0 else 0) * min(1, (v if v < .5 else 1 - v) * 2.0)
            return (cos(a) * k - .1, sin(a) * (3.6 + (k - 4.4) * .45), 67.2 - .35 * (k - 4.4) * .8 - .5 * sin(a) ** 2 + (.0 if r else .22))
        m.grid(brim, 24, 10, CLOTH, cl, HEAD, False)
        m.blob((4.35, 0, 69.2), (.3, .9, .6), WEB, acc, HEAD, 4)
        m.grid(lens(65.0, 66.75, 4.05, 2.5, .55), 40, 12, GLASS, (.10, .055, .02), HEAD, False)          # tinted glasses
        m.path([(cos(a) * 4.66 - .15, sin(a) * 3.26, 66.75 + .02) for a in (i * .15 - 1.2 for i in range(17))], .10, HIDE, (.05, .05, .05), HEAD, 6)
        for s in (-1, 1):
            m.path([(1.4, s * 3.12, 66.65), (-1.2, s * 3.25, 66.3)], .11, HIDE, (.05, .05, .05), HEAD, 6)
            m.blob((0, s * 3.75, z0 - .3), (1.55, .85, 2.0), HIDE, (.12, .13, .12), HEAD, 3.2)
            m.blob((0, s * 4.5, z0 - .3), (1.1, .25, 1.45), METAL, (.24, .26, .22), HEAD, 3)
        m.path([(-.2, s, z) for s, z in ((3.9, 66.8), (3.95, 68.6), (3.2, 70.6), (1.4, 71.5), (-1.4, 71.5), (-3.2, 70.6), (-3.95, 68.6), (-3.9, 66.8))], .28, HIDE, (.10, .10, .10), HEAD, 8)
        m.tube([(-.2, 0, 57.4, 4.9, 5.4), (0, 0, 58.6, 4.5, 4.7), (.35, 0, 60.0, 3.7, 3.7), (.2, 0, 61.2, 3.0, 2.95)], CLOTH + 4, acc, lambda p: (CHEST, HEAD, .35 * smooth(58, 61, p[2])), 26, 2, .05)
        m.blob((4.6, .4, 57.6), (.9, 1.5, 1.1), CLOTH + 4, acc, CHEST)
        m.blob((4.9, .9, 55.4), (.45, 1.2, 2.2), CLOTH + 4, acc, CHEST, 2.4)
    else:                                                  # shell helmet, headset, raised goggles
        def shell(u, v):
            a, q = 2 * pi * u, v
            c, s = cos(a), sin(a)
            rim = 67.15 - 2.5 * smooth(.25, -.35, c) + .25 * smooth(.6, 1, c)
            top = 71.75
            e = q * pi / 2
            flare = 1 + .055 * exp(-(q / .10) ** 2)
            return (-.15 + c * 5.05 * cos(e) ** .82 * flare, s * 4.25 * cos(e) ** .82 * flare, rim + (top - rim) * sin(e) ** 1.05)
        m.grid(shell, 36, 18, CLOTH, cl, HEAD)
        m.grid(lambda u, v: tuple(b + (a - b) * (.965 if v < 1 else .9) if i < 2 else a - .03 for i, (a, b) in enumerate(zip(shell(1 - u, v * .55), (-.15, 0, 0)))), 36, 6, HIDE, (.10, .10, .10), HEAD)
        for s in (-1, 1):
            m.blob((-.3, s * 4.35, 67.9), (2.1, .28, .42), METAL, (.12, .13, .13), HEAD, 5)
            m.blob((-.1, s * 3.7, z0 - .5), (1.5, .85, 1.9), HIDE, (.13, .14, .14), HEAD, 3.2)
            m.path([(1.1, s * 3.6, 65.6), (1.8, s * 3.0, 63.2), (2.2, s * 1.5, 61.6), (2.5, 0, 61.2)], .22, WEB, web, HEAD, 6)
            m.blob((1.6, s * 4.25, 69.0), (.7, .3, .55), HIDE, (.09, .09, .09), HEAD, 3)
        m.path([(1.0, 4.4, 64.8), (2.8, 4.1, 63.8), (4.7, 2.5, 63.0), (5.1, 1.4, 62.95)], .13, HIDE, (.07, .07, .07), HEAD, 6)
        m.blob((5.1, 1.0, 62.95), (.32, .55, .32), HIDE, (.06, .06, .06), HEAD)
        m.grid(lens(64.45, 67.35, 4.15, 2.35, .75), 40, 12, HIDE, (.07, .07, .07), HEAD, False)          # goggles
        m.grid(lens(64.85, 66.95, 4.30, 2.02, .62), 40, 12, GLASS, (.05, .06, .07), HEAD, False)
        m.tube([(-.15, 0, 66.95, 5.28, 4.42), (-.15, 0, 67.5, 5.24, 4.40), (-.15, 0, 68.0, 5.10, 4.30)], WEB, (.10, .11, .11), HEAD, 30)
        m.tube([(.2, 0, 60.4, 3.1, 3.0), (.55, 0, 61.6, 3.75, 2.75), (.6, 0, 62.9, 4.05, 2.95), (.55, 0, 64.1, 4.02, 3.10), (.42, 0, 64.9, 4.0, 3.16)], CLOTH, dt, HEAD, 28, 2, .012)
        m.blob((-4.6, 0, 69.6), (.4, .9, .55), WEB, acc, HEAD, 4)
        m.tube([(-.2, 0, 58.0, 4.0, 4.3), (.1, 0, 59.6, 3.2, 3.3), (.1, 0, 60.8, 2.85, 2.85)], CLOTH, dt, lambda p: (CHEST, HEAD, .3 * smooth(58, 61, p[2])), 22)


def _arm(m, s, kit, sleeve):
    """One arm and gloved hand. The hand is closed round an upright grip."""
    cl, dt, web, boot, acc = kit
    b = UPPER if s > 0 else UPPER + 3
    y = s * 7.6
    bone = lambda p: (b, b + 1, smooth(47.4, 43.0, p[2])) if p[2] > 39 else (b + 1, b + 2, smooth(35.8, 34.2, p[2]))
    m.tube([(.1, y, 35.6, 1.62, 1.45), (.1, y, 36.6, 1.85, 1.7), (.1, y, 38.2, 1.95, 1.8), (.1, y, 41, 2.25, 2.05), (0, y, 43.6, 2.4, 2.2), (0, y, 45.4, 2.3, 2.15),
            (0, y, 47.5, 2.45, 2.25), (0, y, 51, 2.65, 2.45), (0, y - s * .15, 54, 2.85, 2.6), (0, y - s * .5, 56.6, 2.8, 2.5), (0, y - s * 1.4, 58.6, 2.0, 1.9)],
           CLOTH, cl, bone, 20, 2, .045)
    m.tube([(.1, y, 36.0, 1.98, 1.82), (.1, y, 36.6, 2.08, 1.92), (.1, y, 37.4, 2.06, 1.9)], CLOTH, dt, bone, 20)
    m.blob((0, y + s * 2.25, 52.4), (1.45, .45, 1.6), WEB, acc, b, 5)
    m.blob((-1.6, y, 45.0), (1.15, 1.9, 2.3), HIDE, (.14, .13, .12), lambda p: (b, b + 1, .5), 3)
    G, G2 = (.16, .15, .13) if s and kit is KIT[0] else (.11, .12, .12), web
    h = b + 2
    m.tube([(.1, y, 34.2, 1.45, .95), (.1, y, 35.4, 1.5, 1.25), (.1, y, 36.4, 1.72, 1.55), (.1, y, 36.9, 1.7, 1.5)], WEB, G2, lambda p: (b + 1, h, smooth(36.4, 35.0, p[2])), 16)
    m.blob((.1, y + s * .25, 32.9), (1.72, .72, 2.1), HIDE, G, h, 2.7, 18, 12)
    m.blob((.1, y + s * .95, 33.0), (1.35, .28, 1.4), WEB, G2, h, 3.4)
    for i in range(4):                                     # fingers curl round toward the palm
        x = 1.45 - i * .92
        k = (.95, 1.03, 1.0, .84)[i]
        P = [(x, y + s * .38, 31.4), (x, y + s * .25, 30.0), (x, y - s * .75 * k, 29.05), (x, y - s * 1.95 * k, 29.45), (x, y - s * 2.3 * k, 30.55)]
        m.path(P, [.44, .44, .42, .39, .34], HIDE, G, h, 10)
        m.blob((x, y + s * .60, 31.1), (.40, .26, .42), WEB, G2, h, 2.5, 8, 6)
    m.path([(1.5, y - s * .1, 34.0), (2.25, y - s * .9, 32.6), (2.1, y - s * 1.9, 31.4), (1.3, y - s * 2.5, 30.8)], [.62, .54, .46, .38], HIDE, G, h, 10)


def build(team):
    """Returns the mesh and the index range that holds the arms alone (drawn in first person)."""
    m, kit = Skin(), KIT[team]
    cl, dt, web, boot, acc = kit
    _arm(m, 1, kit, True)
    _arm(m, -1, kit, True)
    arms = len(m.i)
    # trousers
    for s in (1, -1):
        t = THIGH if s > 0 else THIGH + 3
        y = s * 3.9
        bone = lambda p, t=t: (PELVIS, t, smooth(38.5, 33.5, p[2])) if p[2] > 30 else (t, t + 1, smooth(22.6, 17.6, p[2])) if p[2] > 9 else (t + 1, t + 2, smooth(6, 3.2, p[2]))
        m.tube([(-.1, y, 8.2, 2.3, 2.15), (-.15, y, 9.2, 2.95, 2.7), (-.3, y, 12.5, 2.95, 2.65), (-.35, y, 16, 2.85, 2.6), (.1, y, 19.4, 2.8, 2.6), (.25, y, 21.4, 2.95, 2.75),
                (.1, y, 26, 3.35, 3.1), (0, y, 31, 3.8, 3.5), (-.15, y * .97, 35.5, 4.25, 3.8), (-.1, y * .85, 38.5, 4.3, 3.7)], CLOTH, cl, bone, 22, 2, .04)
        m.blob((-.2, y + s * 3.25, 25.4), (2.1, .85, 3.0), CLOTH, cl, t, 4.5, 18, 12)          # thigh pocket
        m.blob((-.2, y + s * 3.55, 27.7), (2.25, .7, .8), CLOTH, dt, t, 4.5, 14, 8)
        m.blob((2.35, y, 20.0), (1.15, 2.2, 2.7), HIDE, (.15, .14, .13), lambda p, t=t: (t, t + 1, .55), 3.4, 18, 12)
        m.blob((3.05, y, 20.0), (.75, 1.5, 1.8), WEB, web, lambda p, t=t: (t, t + 1, .55), 3.4)
        for z in (17.8, 22.2):
            m.tube([(-.1, y, z - .45, 3.0, 2.85), (-.1, y, z + .45, 3.0, 2.85)], WEB, web, lambda p, t=t, z=z: (t, t + 1, 1 if z < 20 else 0), 18)
        # boots
        m.tube([(-.1, y, 2.4, 2.0, 1.75), (-.15, y, 4.5, 2.05, 1.75), (-.2, y, 7, 2.05, 1.85), (-.2, y, 9.6, 2.3, 2.1)], HIDE, boot, lambda p, t=t: (t + 1, t + 2, smooth(6.5, 3.6, p[2])), 20)

        def foot(u, v, y=y, sole=0):
            a, q = 2 * pi * u, v
            x = -2.9 + 11.2 * q
            ends = sqrt(max(0, 1 - abs(2 * q - 1) ** 5))
            w = (1.55 + .45 * smooth(.3, .72, q)) * ends
            top = 3.9 - 2.2 * smooth(.28, .8, q)
            c, k = cos(a), sin(a)
            if sole:
                return (x + .1, y - s * .15 + (w + .22 * ends) * abs(c) ** .5 * (1 if c > 0 else -1), .62 + .62 * abs(k) ** .4 * (1 if k > 0 else -1) * min(1, ends * 1.6))
            return (x, y - s * .15 + w * c, .7 + (k * (top - .7) if k > 0 else k * .5) * min(1, ends * 1.15))
        m.grid(foot, 20, 18, HIDE, boot, t + 2)
        m.grid(lambda u, v: foot(u, v, sole=1), 20, 18, HIDE, (.055, .05, .045), t + 2)
        for i in range(5):                                  # laces
            z, x = 3.3 + i * 1.15, 2.05 - (0 if i else -.45)
            m.path([(x - .35, y - 1.0, z), (x + .12, y, z + .25), (x - .35, y + 1.0, z)], .14, WEB, web, t + 2 if i < 1 else t + 1, 6)
    # trunk: jacket under a plate carrier
    trunk = lambda p: (PELVIS, SPINE, smooth(39, 45, p[2])) if p[2] < 45 else (SPINE, CHEST, smooth(45.5, 51, p[2]))
    m.tube([(0, 0, 34.2, 3.2, 4.2), (-.1, 0, 36, 4.5, 6.4), (0, 0, 39, 4.6, 6.7), (.1, 0, 43, 4.45, 6.3), (.1, 0, 47, 4.7, 6.6), (0, 0, 52, 4.95, 7.2), (-.2, 0, 56, 4.5, 7.4), (-.35, 0, 58.6, 3.5, 5.8), (-.3, 0, 60, 2.7, 3.4)],
           CLOTH, cl, trunk, 30, 2.3, .02)
    m.tube([(0, 0, 38.4, 4.95, 7.0), (0, 0, 39.2, 5.05, 7.1), (0, 0, 40.2, 4.95, 7.0)], WEB, web, PELVIS, 30, 2.5)      # belt
    m.blob((5.0, 0, 39.3), (.4, 1.1, .85), METAL, (.13, .13, .13), PELVIS, 5)
    m.tube([(.1, 0, 44.2, 5.0, 6.95), (.1, 0, 45.2, 5.25, 7.15), (.1, 0, 49.5, 5.35, 7.35), (.05, 0, 51.2, 5.25, 7.1)], WEB, web, trunk, 30, 2.7)
    for s, x in ((1, 4.9), (-1, -4.85)):                    # front and back plates
        m.blob((x, 0, 50.8), (1.15, 4.7, 6.2), WEB, web, trunk, 5, 26, 18)
        for i in range(3):
            m.blob((x + s * 1.1, 0, 53.1 + i * 1.25), (.16, 4.0, .36), WEB, tuple(c * 1.25 for c in web), CHEST, 5, 16, 6)
    for i in range(3):                                      # magazine pouches
        y = -2.9 + i * 2.9
        m.blob((6.55, y, 47.8), (.95, 1.3, 2.7), WEB, web, SPINE, 5, 16, 12)
        m.blob((6.75, y, 50.1), (.95, 1.36, .75), WEB, tuple(c * .8 for c in web), SPINE, 5, 14, 8)
        m.blob((7.6, y, 49.0), (.12, .3, .9), HIDE, acc if i == 1 else (.1, .1, .1), SPINE, 4, 8, 6)
    m.blob((5.95, 2.6, 56.3), (.35, 1.5, .8), WEB, acc, CHEST, 5)                                   # name tape
    m.blob((5.6, -3.2, 55.0), (.85, 1.1, 2.0), HIDE, (.09, .10, .09), CHEST, 4.5)                    # radio
    m.path([(5.6, -3.7, 57.0), (5.2, -4.1, 60.5), (4.7, -4.4, 63.5)], .12, HIDE, (.05, .05, .05), CHEST, 6)
    for s in (1, -1):
        m.path([(4.9, s * 3.5, 56.4), (3.2, s * 4.1, 59.0), (0, s * 4.4, 60.0), (-3.2, s * 4.1, 59.0), (-4.7, s * 3.5, 56.4)], 1.0, WEB, web, CHEST, 12)
        m.blob((1.2, s * 7.6, 39.6), (1.9, 1.0, 1.9), WEB, web, PELVIS, 4.5)
        m.blob((-2.2, s * 6.9, 39.3), (1.5, 1.2, 2.2), WEB, tuple(c * .85 for c in web), PELVIS, 4.5)
    pack = web if team else dt
    m.blob((-8.1, 0, 51.6), (2.5, 4.5, 6.4), WEB, pack, CHEST, 4.2, 26, 18)
    m.blob((-10.3, 0, 49.6), (1.0, 3.4, 3.4), WEB, tuple(c * .85 for c in pack), CHEST, 4.2, 20, 12)
    m.path([(-8.0, -4.6, 58.4), (-8.1, 0, 58.9), (-8.0, 4.6, 58.4)], 1.65, CLOTH, dt, CHEST, 16)      # bedroll
    m.blob((-.4, -7.6, 32.4), (1.5, .8, 3.2), HIDE, (.10, .10, .10), THIGH + 3, 4)                    # holster
    m.blob((-1.0, -7.9, 36.2), (.8, .55, 1.5), HIDE, (.06, .06, .06), THIGH + 3, 3)
    _head(m, team, kit)
    return m, arms


# --- posing -------------------------------------------------------------------------------------
from arsenal import GRIP, REST, ONE


def frame(yaw, pitch=0.0, roll=0.0):
    """Forward, left, up for a heading; pitch > 0 looks up, roll > 0 leans left."""
    c, s, p, q = cos(yaw), sin(yaw), cos(pitch), sin(pitch)
    f, l, u = (c * p, s * p, q), (-s, c, 0.0), (-c * q, -s * q, p)
    if roll:
        a, b = cos(roll), sin(roll)
        l, u = tuple(x * a - y * b for x, y in zip(l, u)), tuple(y * a + x * b for x, y in zip(l, u))
    return f, l, u


def at(o, F, x, y, z):
    f, l, u = F
    return (o[0] + f[0] * x + l[0] * y + u[0] * z, o[1] + f[1] * x + l[1] * y + u[1] * z, o[2] + f[2] * x + l[2] * y + u[2] * z)


def put(out, b, p, F, k=1.0):
    """Store bone b: its joint at p, axes F. Rows of a 3x4 matrix, rest offset removed."""
    f, l, u = F
    x, y, z = BIND[b]
    i = b * 12
    for r in range(3):
        out[i] = f[r] * k; out[i + 1] = l[r] * k; out[i + 2] = u[r] * k
        out[i + 3] = p[r] - (f[r] * x + l[r] * y + u[r] * z) * k
        i += 4


def limb(out, b, a, c, la, lb, pole, side, k=1.0):
    """Two-bone reach from a to c bending toward `pole`. Returns the end joint and the lower axis."""
    d = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    ln = sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1e-3
    d = (d[0] / ln, d[1] / ln, d[2] / ln)
    ln = min(ln, (la + lb) * .998)
    x = (la * la - lb * lb + ln * ln) / (2 * ln)
    h = sqrt(max(0.0, la * la - x * x))
    e = pole[0] * d[0] + pole[1] * d[1] + pole[2] * d[2]
    q = unit((pole[0] - d[0] * e, pole[1] - d[1] * e, pole[2] - d[2] * e))
    j = (a[0] + d[0] * x + q[0] * h, a[1] + d[1] * x + q[1] * h, a[2] + d[2] * x + q[2] * h)
    end = (a[0] + d[0] * ln, a[1] + d[1] * ln, a[2] + d[2] * ln)
    w = unit(cross(d, q))                                  # hinge axis
    for n, (s, t, ll) in enumerate(((a, j, la), (j, end, lb))):
        u = ((s[0] - t[0]) / ll, (s[1] - t[1]) / ll, (s[2] - t[2]) / ll)
        f = cross(w, u) if side == 0 else cross(u, w)
        l = cross(u, f)
        put(out, b + n, s, (f, l, u), k)
    return end


def hand(out, b, F, grip, left, k=1.0):
    """Close a hand on `grip`. Right: upright grip. Left: cradles from below (1), wraps a pistol (2), or has a grip of its own (3)."""
    f, l, u = F
    if left == 1:
        z = unit([-(l[i] * -.80 + f[i] * .45 + u[i] * .25) for i in range(3)])
        y = unit([-u[i] for i in range(3)])
    elif left == 2:
        z = unit([-(f[i] * .8 - l[i] * .55) for i in range(3)])
        y = unit([l[i] * .8 + f[i] * .5 for i in range(3)])
    else:
        z = (-f[0], -f[1], -f[2])
        y = l
    x = unit(cross(y, z))
    y = cross(z, x)
    s = 1 if left else -1
    # the grip runs through the point 3.9 below the wrist joint and .9 toward the palm
    p = tuple(grip[i] + z[i] * 4.3 * k + y[i] * s * 1.0 * k for i in range(3))
    put(out, b, p, (x, y, z), k)
    return p


def pose(r, t, held):
    """Bone matrices for a rider, and the frame of the weapon in hand: (matrices, origin, axes)."""
    m, out = r.m, array('f', bytes(16 * 48))
    A = r.__dict__.setdefault('anim', dict(t=t, ph=0.0, c=0.0, air=0.0, sp=0.0, surf=0.0, mf=1.0, ml=0.0, away=0.0))
    dt = max(0.0, min(.1, t - A['t']))
    A['t'] = t
    ease = lambda key, to, k: A.__setitem__(key, A[key] + (to - A[key]) * min(1, dt * k))
    sp = m.speed()
    ease('c', 1.0 if m.ducked else 0.0, 14)
    ease('surf', 1.0 if m.surf > 0 else 0.0, 9)
    ease('air', 0.0 if m.ground or m.surf > 0 else 1.0, 11)
    ease('sp', min(sp, 260) if m.ground else 0.0, 10)
    yaw, c, s = r.yaw, cos(r.yaw), sin(r.yaw)
    if sp > 15:
        ease('mf', (m.vx * c + m.vy * s) / sp, 10)
        ease('ml', (m.vy * c - m.vx * s) / sp, 10)
    crouch, surf, air, v = A['c'], A['surf'], A['air'], A['sp']
    run = smooth(110, 230, v)
    stride = 7 + 11 * min(1, v / 230)
    duty = .60 - .24 * run
    A['ph'] = (A['ph'] + dt * v * duty / (2 * stride)) % 1.0
    ph, go = A['ph'], min(1, v / 60)
    two = held not in ONE
    base = m.z - (18 if m.ducked else 36)
    wide = max(surf, .0)
    hip = 36.7 - 21.5 * crouch - 8.5 * wide - 1.1 * run - 2 * air * (1 - crouch) + sin(ph * 4 * pi) * (.5 + .7 * run) * go * (1 - crouch) + .12 * sin(t * 1.9 + r.yaw)
    o = (m.x, m.y, base)
    blade = (.42 if two else -.12) * (1 - .4 * run)          # stand side-on to the target
    lean = .05 + .13 * run + .62 * crouch + .30 * surf + .1 * air
    G = frame(yaw)
    # pelvis turns part of the way into the direction of travel
    turn = atan2(A['ml'], abs(A['mf']) + .25) * (1 if A['mf'] >= 0 else -1) * .5 * go
    Hf = frame(yaw - blade * .6 * (1 - go * .7) + turn, -lean * .35)
    pel = at(o, G, -3.2 * crouch + 1.0 * run - 1.2 * surf, 0, hip)
    put(out, PELVIS, pel, Hf)
    aim = max(-.9, min(.9, r.pitch))
    Sf = frame(yaw - blade * .8 + turn * .4, -lean * .8 + aim * .18, .10 * surf)
    sp0 = at(pel, Hf, 0, 0, 6)
    put(out, SPINE, sp0, Sf)
    Cf = frame(yaw - blade, -lean + aim * .38)
    ch = at(sp0, Sf, 0, 0, 6)
    breath = .12 * sin(t * 1.9 + r.next_fire)
    put(out, CHEST, at(ch, Cf, 0, 0, breath), Cf)
    hd = at(ch, Cf, .1, 0, 10.5)
    Ef = frame(yaw, aim * .85 - .04, -.13 if two else 0)
    put(out, HEAD, at(hd, Ef, .8 * lean, 0, 0), Ef)
    # feet
    for i, sd in enumerate((1, -1)):
        p = (ph + (.5 if i else 0)) % 1.0
        if p < duty:
            k, lift = 1 - 2 * p / duty, 0.0
        else:
            q = (p - duty) / (1 - duty)
            k, lift = -1 + 2 * q * q * (3 - 2 * q), sin(pi * q) * (4 + 8 * run)
        x = (4.2 * sd if two else -2.0 * sd) * (1 - go) + A['mf'] * k * stride * go
        y = (4.4 + 1.3 * (1 - go)) * sd + A['ml'] * k * stride * go
        z, toe = lift * go, .55 * lift / 12 * go * (1 if A['mf'] > 0 else -1)
        if crouch > .02:
            x += crouch * (7.5 if i == 0 else -8.5) * (1 - go * .6)
            y += crouch * sd * 1.5
            toe += crouch * (.85 if i else 0) * (1 - go * .6)
            z += crouch * (2.2 if i else 0) * (1 - go * .6)
        if surf > .02:
            x, y, z = x + (13 * sd - x) * surf, y + (6 * sd - y) * surf, z + (1.0 - z) * surf
        if air > .02:
            x, y, z = x + ((8 if i == 0 else -11) - x) * air, y + (5 * sd - y) * air, z + ((8 if i == 0 else 12) - z) * air
            toe += air * (.2 if i == 0 else .8)
        out_ = .16 * sd + turn * .6
        Ff = frame(yaw + out_, -toe)
        a = at(at(o, G, x, y, z), Ff, 0, 0, 3.8 + 3.0 * max(0, toe))
        th = at(pel, Hf, 0, 3.9 * sd, -1.5)
        pole = at((0, 0, 0), Hf, 1.0, .16 * sd + .25 * crouch * sd + .2 * surf * sd, .1)
        e = limb(out, THIGH + 3 * i, th, a, 16.5, 16.2, pole, 1)
        put(out, FOOT + 3 * i, e, Ff)
    # weapon and hands
    Wf = frame(yaw + (.0 if two else .0), r.pitch if abs(r.pitch) < 1.2 else 1.2 * (1 if r.pitch > 0 else -1))
    kick = max(0.0, 1 - (t - r.flash) * 11)
    shr, shl = at(ch, Cf, 0, -7.4, 6.6), at(ch, Cf, 0, 7.4, 6.6)
    K = .85
    loading = 0.0
    if r.reload_at:
        loading = sin(pi * max(0, min(1, 1 - (r.reload_at - t) / max(.1, r.w.reload))))
    if two:
        g = at(shr, Wf, 14.6 - 1.6 * kick , 2.6, 2.4 - 3.5 * loading)
        Wf = frame(yaw + .25 * loading, max(-1.2, min(1.2, r.pitch)) + .30 * loading + .02 * kick)
    elif held == 'knife':
        hit = max(0.0, 1 - (t - r.flash) * 4)
        g = at(ch, Wf, 10 + 14 * hit, -5, 1 + 2 * hit)
        Wf = frame(yaw + .5 - .5 * hit, r.pitch + .5 - .4 * hit)
    else:
        g = at(ch, Wf, 19 - 1.8 * kick - 4 * loading, -9.3 if held == 'elite' else -1.2, 9.6 - 3 * loading)
    q = GRIP[held]
    grip = at(g, Wf, q[0] * K, 0, q[2] * K)
    wr = hand(out, HAND + 3, Wf, grip, 0)
    pr = at((0, 0, 0), Cf, -.25, -.75 if two else -.5, -1)
    limb(out, UPPER + 3, shr, wr, 11.4, 10.2, pr, 0)
    free = surf * (0 if r.foe else 1)
    if held == 'knife':
        F2, tgt, mode = Wf, at(ch, Wf, 11, 6, 0), 0
    else:
        q = REST[held]
        tgt = at(g, Wf, q[0] * K, q[1] * (K if held == 'elite' else 1), q[2] * K)
        mode = 1 if two else 3 if held == 'elite' else 2
        F2 = Wf
        if loading:                                          # left hand fetches a magazine
            w = smooth(.1, .8, loading)
            pouch = at(sp0, Sf, 8, 3, 4)
            tgt = tuple(a + (b - a) * w for a, b in zip(tgt, pouch))
    if free > .02:                                           # arm out for balance on a ramp
        bal = at(ch, G, 3, 24, 7 + sin(t * 2.3) * 2)
        tgt = tuple(a + (b - a) * free for a, b in zip(tgt, bal))
    lh = array('f', bytes(16 * 48))
    wr = hand(lh, HAND, F2, tgt, mode)
    if dist(wr, shl) > 21.4:                                 # keep the hand on the arm at full stretch
        d = unit([wr[i] - shl[i] for i in range(3)])
        e = tuple(shl[i] + d[i] * 21.4 for i in range(3))
        tgt = tuple(tgt[i] + e[i] - wr[i] for i in range(3))
        wr = hand(lh, HAND, F2, tgt, mode)
    out[HAND * 12:HAND * 12 + 12] = lh[HAND * 12:HAND * 12 + 12]
    limb(out, UPPER, shl, wr, 11.4, 10.2, at((0, 0, 0), Cf, -.1, .55, -1), 0)
    return out, g, Wf


def dist(a, b):
    return sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def fall(mats, feet, yaw, k, side):
    """Topple a finished pose: k runs 0 to 1, backwards and a little to one side."""
    e = k * k * (3 - 2 * k)
    ax = (-sin(yaw + side), cos(yaw + side), 0.0)
    a = -1.47 * e
    c, s = cos(a), sin(a)
    x, y = ax[0], ax[1]
    R = ((c + x * x * (1 - c), x * y * (1 - c), y * s), (x * y * (1 - c), c + y * y * (1 - c), -x * s), (-y * s, x * s, c))
    out = array('f', mats)
    drop = -4.0 * e + 7.2 * e
    for b in range(16):
        i = b * 12
        M = [mats[i + 4 * r:i + 4 * r + 4] for r in range(3)]
        p = [M[0][3] - feet[0], M[1][3] - feet[1], M[2][3] - feet[2]]
        for r in range(3):
            for q in range(3):
                out[i + 4 * r + q] = R[r][0] * M[0][q] + R[r][1] * M[1][q] + R[r][2] * M[2][q]
            out[i + 4 * r + 3] = R[r][0] * p[0] + R[r][1] * p[1] + R[r][2] * p[2] + feet[r] + (drop if r == 2 else 0)
    return out


def arms(eye_o, F, L, U, held, k, sway, load):
    """First-person arms: hands on the weapon whose origin is eye_o, scaled by k."""
    out = array('f', bytes(16 * 48))
    W = (F, L, U)
    q = GRIP[held]
    grip = at(eye_o, W, q[0] * k, 0, q[2] * k)
    wr = hand(out, HAND + 3, W, grip, 0, k)
    s = k * 1.0
    limb(out, UPPER + 3, at(wr, W, -19 * s, -5 * s, -9.5 * s), wr, 11.4 * s, 10.2 * s, at((0, 0, 0), W, 0, -.5, -1), 0, s)
    if held == 'knife':
        far = at(eye_o, W, -40, 0, -40)
        for b in (UPPER, FORE, HAND):
            put(out, b, far, W, .01)
        return out
    q = REST[held]
    tgt = at(eye_o, W, q[0] * k - 9 * load, q[1] * k + 2 * load, q[2] * k - 9 * load)
    wr = hand(out, HAND, W, tgt, 3 if held == 'elite' else 2 if held in ONE else 1, k)
    limb(out, UPPER, at(wr, W, -17 * s, 7 * s, -11 * s), wr, 11.4 * s, 10.2 * s, at((0, 0, 0), W, 0, .6, -1), 0, s)
    return out

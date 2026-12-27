"""Steering for computer riders. They get no special movement: the pilot only
chooses a wish direction, and the same physics as the player does the rest."""
from math import sqrt

LOOK = .3          # seconds of anticipation


class Pilot:
    def __init__(self, route):
        self.route, self.i = route, 0

    def steer(self, m, dt):
        """Wish direction that keeps mover `m` on its line. None once the route is over."""
        rt = self.route
        while self.i < len(rt) - 1:
            a, b = rt[self.i], rt[self.i + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            if (m.x - a[0]) * dx + (m.y - a[1]) * dy > dx * dx + dy * dy:
                self.i += 1
            else:
                break
        else:
            return None
        if m.ground:
            tx, ty = rt[0][:2] if self.i == 0 else rt[self.i + 1][:2]
            if self.i == 0 and abs(m.x - rt[0][0]) < 30:
                tx, ty = rt[1][:2]
            dx, dy = tx - m.x, ty - m.y
            ln = sqrt(dx * dx + dy * dy) or 1.0
            return dx / ln, dy / ln
        a, b = rt[self.i], rt[self.i + 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = sqrt(dx * dx + dy * dy)
        dx, dy = dx / ln, dy / ln
        px, py = dy, -dx                                       # right of the line
        sp = m.speed()
        if self.i == len(rt) - 2:                              # last hop: air-brake to land
            t = max(.05, (m.vz + sqrt(max(0.0, m.vz ** 2 + 1600 * max(0.0, m.z - b[2])))) / 800)
            wx, wy = (b[0] - m.x) / t - m.vx, (b[1] - m.y) / t - m.vy
            ln = sqrt(wx * wx + wy * wy)
            return (wx / ln, wy / ln) if ln > 40 else (0.0, 0.0)
        if sp < 120:
            return dx, dy
        # compare where we will be shortly with where the line will be, so bends are anticipated
        go = (m.x - a[0]) * dx + (m.y - a[1]) * dy + sp * LOOK
        j = self.i
        while go > ln and j < len(rt) - 2:
            go -= ln
            j += 1
            a, b = rt[j], rt[j + 1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            ln = sqrt(dx * dx + dy * dy)
            dx, dy = dx / ln, dy / ln
        err = (a[0] + dx * go - m.x - m.vx * LOOK) * px + (a[1] + dy * go - m.y - m.vy * LOOK) * py
        if abs(err) < 2:
            return 0.0, 0.0
        s = 1 if err > 0 else -1
        # turning means pushing at right angles to where we are going
        ux, uy = m.vy / sp, -m.vx / sp
        if ux * px + uy * py < 0:
            ux, uy = -ux, -uy
        return ux * s, uy * s


class Tour:
    """A chain of rides and tower climbs, e.g. a whole timed run or endless laps."""

    def __init__(self, world, legs, loop=False):
        self.world, self.legs, self.loop, self.k = world, legs, loop, 0
        self.ride = None

    @property
    def target(self):
        leg = self.legs[self.k % len(self.legs)]
        return leg[1] if leg[0] == 'tower' else None

    def fired(self):
        self.k += 1
        self.ride = None

    def steer(self, m, dt):
        if self.k >= len(self.legs) and not self.loop:
            return None
        kind, arg = self.legs[self.k % len(self.legs)]
        if kind == 'ride':
            if self.ride is None:
                self.ride = Pilot(arg)
            wd = self.ride.steer(m, dt)
            if wd is not None and not (m.ground and self.ride.i > len(arg) - 4):
                return wd
            self.k += 1
            self.ride = None
            return 0.0, 0.0
        return climb(self.world.towers[0], m)


def climb(t, m):
    """Walk to the tower door facing us, go in and stay centred in the wind."""
    x, y = m.x - t['x'], m.y - t['y']
    r = sqrt(x * x + y * y) or 1.0
    s = m.speed()
    if s > 330 and r > 260 and x * m.vx + y * m.vy > -.4 * r * s:
        return -m.vx / s, -m.vy / s
    dx, dy = (1 if x > 0 else -1, 0) if abs(x) > abs(y) else (0, 1 if y > 0 else -1)
    off = abs(x * dy - y * dx)
    if r < 215 or off < 45:
        gx, gy = -x, -y
    else:                                        # line up with the door first
        out = max(340.0, min(930.0, r))
        gx, gy = dx * out - x, dy * out - y
    if not m.ground:                             # damped homing
        gx, gy = gx * 2 - m.vx, gy * 2 - m.vy
    ln = sqrt(gx * gx + gy * gy)
    return (gx / ln, gy / ln) if ln > 12 else (0.0, 0.0)

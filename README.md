# Updraft

An original first-person surf shooter. The game itself (physics, levels, bots, rendering, sound, HUD)
is Python, run in the browser by Pyodide. Drawing uses WebGL 2. Nothing to install.

    python3 server.py        then open http://localhost:8000

## Playing with friends

One person creates a room and reads out its five-letter code; the others type it and press Join.

* **On an office network:** one computer runs `python3 server.py`. It prints an address such as
  `http://192.168.1.20:8000`. Everybody opens that address. The computer's firewall must let the port through.
  Anyone on the network who has the address can open the game, and the traffic is not encrypted.
* **Over the internet, with a friend somewhere else:** only ONE of you runs the server, with `py server.py online`
  (on Windows: double-click `Play online.bat`). It prints a public `https://...` link. The friend opens that link, the one running the server opens
  `http://localhost:8000`; one creates a room, the other types its code. The friend installs and runs nothing. Each of you running your own
  server does not work: those are two separate games that cannot see each other. The link uses cloudflared (`winget install Cloudflare.cloudflared`, once); without it, ssh through
  localhost.run, which is far too slow for a match; it lasts while the window is open and is new each time.
  Anyone who has the link can open the game while it is up.
* **On claude.ai:** everybody opens the shared page, signed in. Rooms there use the page's own live connection.

Each computer runs its own player. The host's computer also runs bots, clock and score; if the host leaves, another takes over.

| File | What it does |
| --- | --- |
| `web/py/physics.py` | Collision, friction, air strafing, bunny hops, ramp sliding. Tuning constants at the top |
| `web/py/world.py` | The two sky maps, built from code |
| `web/py/town.py` | Saffron Wells, the desert town: walls, props, collision, bot routes |
| `web/py/arsenal.py` | Every weapon: prices, damage, ammunition, the buy menu pages, and the models built from simple shapes |
| `web/py/soldier.py` | The two soldier models at human size, their skeleton and poses |
| `web/py/surfaces.py` | Plaster, brick, stone, sand, wood and other textures, painted at start-up |
| `web/py/bsp.py` | Counter-Strike 1.6 map files: collision, light, teleports, push fields, water, ladders, doors |
| `web/py/pilot.py` | Steering for bots and the pace rider |
| `web/py/game.py` | Shooting, buying, armour, grenades, scoring, bots, tower and cannon, ring race, timed run |
| `web/py/netplay.py`, `web/net.js` | Rooms: what players tell each other, and how it travels |
| `web/py/render.py`, `audio.py`, `app.py` | Graphics, synthesised sound, input and HUD |
| `web/boot.js` | Loads the Python runtime |
| `web/pyodide/` | Python runtime (Pyodide 314.0.8, MPL-2.0; Python's library as a script file, made by `tools/pack.py`) |

Maps, all original: **Saffron Wells** (desert town with a sunken well, bridge, market, caravan yard and rooms to enter),
**Cloud Harbour** (two five-ramp lanes a side, a wind tower with a cannon on top, two circular rings,
side islets, shortcuts) and **The Long Drop** (ten ramps, a tower, then the Corkscrew or the Needle).
Modes: Skirmish (town, harbour or Chalk Sound), Ring race (three laps), timed run, free surf. Graphics has three levels and an automatic setting.
Resolution: automatic draws 1080 lines (720 on phones), or pick 720, 900, 1080 or 1440.

Tests: `python3 tests/test_surf.py`, `python3 tests/test_game.py`, `python3 tests/test_arms.py` (buys and fires every weapon), `python3 tests/test_net.py`, `node tests/room_test.js <url> [server|claude]`, `node tests/browser_test.js <url> [surf|tower|chalk|town]`.

After changing anything in `web/py/`, run `python3 tools/pack.py`: it renews `web/game.js`, which is used where a host refuses `.py` files.

## Map files

`web/py/bsp.py` plays Counter-Strike 1.6 maps (`.bsp`, Half-Life version 30) that the player supplies: "Open a map file" in the menu
takes a `.bsp`, the `.zip` it came in, or a `.wad` with surface pictures. Put files in `web/maps/` and `server.py` offers them to
everybody who opens the page. Many maps take surface pictures from the original game's `halflife.wad`; copy that there too if you own it.
Maps belong to their makers: do not put them on a public page without their consent.
Tests: `python3 tests/test_bsp.py <map.bsp>`, `node tests/file_test.js <url> <map> <name>`.

## Smoothness

Graphics is set to Automatic: it starts from the kind of graphics card, lowers effects and then sharpness while frames take longer than about 20 ms, and remembers the result. Choosing High, Medium or Low fixes it. The menu shows frames a second, the lines drawn and the graphics card in use. `node tests/speed_test.js <url>` checks this.

## Buy menu

B opens it in a team fight, near your start or in a buy zone. Number keys pick, as in 1.6: B 4 2 buys an AK-47 for the Embers. The Embers get the terrorist guns and the Tides the counter-terrorist ones.
A new gun comes with one magazine; 6 and 7 in the menu, or the `,` and `.` keys, buy the rest. Right mouse button: scope (two steps on sniper rifles), silencer (USP, M4A1), burst (Glock, FAMAS), knife stab, or raise the shield.

## Third-party parts

`web/pyodide/` is [Pyodide](https://github.com/pyodide/pyodide) 314.0.8 (Mozilla Public License 2.0) with the Python standard library (PSF License).

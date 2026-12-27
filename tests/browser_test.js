// End-to-end check with real key presses. Needs Playwright and a running server:
//   python3 server.py 8011 &   node tests/browser_test.js http://localhost:8011/ [surf|tower|chalk|town]
const { chromium } = require('playwright');
const part = process.argv[3] || 'all', run = k => part === 'all' || part === k;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 420, height: 260 } });
  const bad = []; p.on('pageerror', e => bad.push(e.message));
  const ok = (n, v) => { console.log(v ? 'ok  ' : 'FAIL', n); if (!v) bad.push(n); };
  const me = () => p.evaluate(() => { const g = updraft.game, m = g.me.m; return { x: m.x, y: m.y, z: m.z, v: m.speed(), surf: m.surf, cur: g.me.cur, cash: g.me.cash }; });
  const until = async (f, ms = 15000) => { const t = Date.now(); let s; while (Date.now() - t < ms) { s = await me(); if (f(s)) return s; await p.waitForTimeout(15); } return null; };
  // waitForFunction checks once per drawn frame, which can be once a second here, so check on a clock instead
  const when = async (f, ms) => { const t = Date.now(); while (Date.now() - t < ms) { if (await p.evaluate(f)) return true; await p.waitForTimeout(25); } return false; };
  await p.addInitScript(() => localStorage.getItem('updraft') || localStorage.setItem('updraft', JSON.stringify({ v: 2, res: 240, gfx: 0 })));  // light settings: tests often run without a graphics card
  // Key presses need a steady frame rate, which software rendering cannot give: skip the pixel work unless GPU=1.
  // A headless browser may also slow to one frame a second when the picture stays the same, so frames come from a timer.
  // Putting the canvas on screen in software can take seconds per frame, so it stays undisplayed too.
  if (!process.env.GPU) await p.addInitScript(() => { addEventListener('DOMContentLoaded', () => { document.getElementById('view').style.visibility = 'hidden'; }); WebGL2RenderingContext.prototype.clear = () => {}; window.requestAnimationFrame = f => setTimeout(() => f(performance.now()), 16); for (const k of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced', 'blitFramebuffer', 'generateMipmap']) WebGL2RenderingContext.prototype[k] = () => {}; });
  await p.goto(process.argv[2]); await p.waitForSelector('#menu.show', { timeout: 90000 });
  let s;
  if (run('surf')) {
  await p.click('#go-skirmish'); await p.waitForTimeout(300);
  await p.keyboard.press('b'); await p.keyboard.press('3'); await p.keyboard.press('2');
  s = await me(); ok('buying an MP5 (B 3 2) switches to it and charges $1500', s.cur === 'mp5' && s.cash === 100);
  await p.keyboard.press('3'); ok('3 selects the melee weapon', (await me()).cur === 'knife');
  await p.keyboard.press('Escape'); ok('Esc pauses', await p.isVisible('#pause'));
  await p.click('#quit'); ok('back to menu', await p.isVisible('#menu'));
  await p.click('#go-free'); await p.waitForTimeout(200);
  // follow the menu's instructions: left ramp's right-hand side, hold A
  // tap sideways into the take-off lane (slow machines overshoot a single long press)
  for (let i = 0; i < 40; i++) { s = await me(); if (s.x < -150 && s.x > -260) break;
    const k = s.x >= -150 ? 'a' : 'd'; await p.keyboard.down(k); await p.waitForTimeout(40); await p.keyboard.up(k); await p.waitForTimeout(150); }
  ok('lined up at x ' + (s.x | 0), s.x < -150 && s.x > -260);
  await p.keyboard.down('w'); ok('walks off the dock', await until(s => s.y > -13175)); await p.keyboard.up('w');
  await p.keyboard.down('a'); ok('touches the ramp', await until(s => s.surf > 0));
  s = await until(s => s.v > 700 && s.surf > 0); if (!s) console.log(await me()); ok('surfs past 700 u/s holding only A ' + (s ? `(z ${s.z | 0}, ${s.v | 0} u/s)` : ''), s);
  await p.keyboard.press('z'); await p.waitForTimeout(700); await p.keyboard.press('x'); await p.keyboard.up('a');
  await p.keyboard.press('Escape'); await p.click('#quit'); }
  // the tower: walk in from the island, ride the wind, get fired by the cannon
  if (run('tower')) {
  await p.click('#go-laps'); await p.waitForTimeout(200);
  ok('ring race shows lap and place', /Place \d of \d/.test(await p.textContent('#place')) || await when(() => /Place \d of \d/.test(document.querySelector('#place').textContent), 9000));
  await when(() => updraft.game.t > 3.1, 20000);
  await p.keyboard.down('w');
  ok('the wind lifts you up the tower', await until(s => s.z > 1200, 25000));
  ok('the cannon loads you and names its target', await when(() => { const a = document.querySelector('#aim.show'); return !!a && /Cannon aimed at: \w+/.test(a.textContent); }, 18000));
  s = await until(s => s.v > 600, 12000); ok('the cannon fires you ' + (s ? `(${s.v | 0} u/s)` : ''), s); await p.keyboard.up('w');
  await p.keyboard.press('Escape'); await p.click('#quit'); }
  // the other maps and the lower graphics levels
  if (run('chalk')) {
  await p.click('#go-chalk'); await p.waitForTimeout(400);
  s = await p.evaluate(() => [updraft.world.name, updraft.game.mode, updraft.game.riders.length]); ok('Chalk Sound starts a team fight', s[0] === 'Chalk Sound' && s[1] === 'skirmish' && s[2] > 2);
  s = await me(); await p.keyboard.down('w'); const far = s; s = await until(q => Math.hypot(q.x - far.x, q.y - far.y) > 60); await p.keyboard.up('w'); ok('you can walk on the deck', s);
  await p.keyboard.press('b'); await p.keyboard.press('3'); await p.keyboard.press('2'); ok('the shop works on the deck', (await me()).cur === 'mp5');
  await p.keyboard.press('Escape'); await p.click('#quit');
  await p.selectOption('#c-map', '3'); await p.click('#go-free'); await p.waitForTimeout(300);
  ok('free surf opens it too', await p.evaluate(() => updraft.world.name === 'Chalk Sound' && updraft.game.mode === 'free'));
  await p.keyboard.press('Escape'); await p.click('#quit');
  }
  if (run('town')) {
  await p.selectOption('#c-map', '1'); await p.selectOption('#c-gfx', '0'); await p.click('#go-free'); await p.waitForTimeout(400);
  ok('free surf opens The Long Drop', await p.evaluate(() => updraft.world.name === 'The Long Drop'));
  await p.keyboard.press('Escape'); await p.click('#quit'); await p.click('#go-run'); await p.waitForTimeout(400);
  ok('timed run starts', await p.evaluate(() => updraft.game.mode === 'run'));
  // the desert town: menu button, walking, shooting, the 1080-line output
  await p.keyboard.press('Escape'); await p.click('#quit'); await p.selectOption('#c-res', '1');
  await p.click('#go-town'); await p.waitForTimeout(400);
  ok('Saffron Wells starts a team fight', await p.evaluate(() => updraft.world.name === 'Saffron Wells' && updraft.game.mode === 'skirmish'));
  ok('720p setting draws 720 lines', await when(() => document.getElementById('view').height === 720, 20000));
  s = await me(); const at = s; await p.keyboard.down('w'); ok('you can walk in the town', await until(s => Math.hypot(s.x - at.x, s.y - at.y) > 60, 20000)); await p.keyboard.up('w'); }
  ok('no Python error', !(await p.textContent('#error')));
  await b.close(); console.log(bad.length ? bad : 'all passed'); process.exit(bad.length ? 1 : 0);
})();

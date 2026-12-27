// Two real browser pages in one room. Needs Playwright and a running server:
//   python3 server.py 8011 &   node tests/room_test.js http://localhost:8011/ [server|claude] [shots folder]
// "claude" replaces the hosted page's live rooms by a stand-in with the same calls, so it cannot prove the real ones work.
const { chromium } = require('playwright');
const [,, url, kind = 'server', shots] = process.argv;
const standIn = () => {
  const id = Math.random().toString(36).slice(2, 12);
  const join = async name => {
    const line = new BroadcastChannel(name), all = new Map([[id, {}]]), fns = new Set();
    const peer = p => Object.freeze({ peer: p, by: null, isMe: p === id, sameTab: p === id, kind: 'viewer', guest: false, presence: all.get(p), updatedAt: 0 });
    const tell = (joined, updated, left) => fns.forEach(f => f({ peers: [...all.keys()].map(peer), joined, updated, left }));
    line.onmessage = ({ data: [p, s, hi] }) => {
      if (!s) { const was = peer(p); all.delete(p); return tell([], [], [was]); }
      const fresh = !all.has(p); all.set(p, s); if (hi) line.postMessage([id, all.get(id)]);
      tell(fresh ? [peer(p)] : [], fresh ? [] : [peer(p)], []);
    };
    line.postMessage([id, {}, true]);
    return { name, connected: () => true, onConnection: f => { queueMicrotask(() => f(true)); return () => {}; },
      onPeers: f => { fns.add(f); queueMicrotask(() => f({ peers: [...all.keys()].map(peer), joined: [...all.keys()].map(peer), updated: [], left: [] })); return () => fns.delete(f); },
      presence: async s => { if (JSON.stringify(s).length > 4096) throw { code: 'invalid_argument' }; all.set(id, { ...all.get(id), ...s }); line.postMessage([id, all.get(id)]); },
      leave: async () => { line.postMessage([id, null]); line.close(); } };
  };
  window.claude = { use: async n => n === 'room' ? { join } : null };
};
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const cx = await b.newContext({ viewport: { width: shots ? 1100 : 420, height: shots ? 720 : 300 } });
  const bad = [], ok = (n, v) => { console.log(v ? 'ok  ' : 'FAIL', n); if (!v) bad.push(n); };
  await cx.addInitScript(() => { localStorage.setItem('updraft', JSON.stringify({ v: 2, res: 240, gfx: 0 })); });
  if (!process.env.GPU) await cx.addInitScript(() => { for (const k of ['drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced', 'blitFramebuffer', 'generateMipmap']) WebGL2RenderingContext.prototype[k] = () => {}; });
  if (kind === 'claude') await cx.addInitScript(standIn);
  const open = async () => { const p = await cx.newPage(); p.on('pageerror', e => bad.push(e.message)); await p.goto(url); return p; };
  const [A, B] = await Promise.all([open(), open()]);
  await Promise.all([A, B].map(p => p.waitForSelector('#menu.show', { timeout: 90000 })));
  const wait = (p, f, a) => p.waitForFunction(f, a, { timeout: 15000 }).then(() => true, () => false);
  await A.fill('#nick', 'Ana'); await B.fill('#nick', 'Ben');
  await A.click('#mk-room'); ok('creating opens the room', await wait(A, () => document.querySelector('#room.show')));
  const code = await A.textContent('#room-code'); ok('code has five letters: ' + code, /^[A-Z]{5}$/.test(code));
  if (kind === 'server') ok('shows an address for friends: ' + await A.textContent('#room-how'), /http:\/\/[\d.a-z]+:\d+/.test(await A.textContent('#room-how')));
  await B.fill('#code', code === 'ZZZZZ' ? 'YYYYY' : 'zzzzz'); await B.click('#join button');
  ok('a wrong code says so', await wait(B, () => /There is no room/.test(document.querySelector('#net-msg').textContent)));
  await B.fill('#code', code.toLowerCase()); await B.click('#join button');
  ok('the right code joins', await wait(B, () => document.querySelector('#room.show') && document.querySelectorAll('#people li').length === 2));
  ok('the host sees both names', await wait(A, () => /Ana/.test(people.textContent) && /Ben/.test(people.textContent)));
  ok('Ben is put on the other team', await wait(A, () => document.querySelectorAll('#people .t1').length === 1));
  await B.click('#rteam0'); ok('team choice reaches the host', await wait(A, () => document.querySelectorAll('#people .t0').length === 2));
  await B.click('#rteam1'); ok('and back', await wait(A, () => document.querySelectorAll('#people .t1').length === 1));
  ok('only the host can start', await B.isHidden('#room-go') && await B.isDisabled('#r-map') && await A.isVisible('#room-go'));
  await A.selectOption('#r-bots', '2'); ok('settings reach the others', await wait(B, () => document.querySelector('#r-bots').value === '2'));
  if (shots) { await A.screenshot({ path: shots + '/room.png' }); }
  await A.click('#room-go');
  ok('both go into the match', (await Promise.all([A, B].map(p => wait(p, () => updraft.game && updraft.game.riders.length === 4)))).every(Boolean));
  ok('no error on either page', !(await A.textContent('#error')) && !(await B.textContent('#error')));
  // stand them face to face, let Ana shoot Ben with the real mouse button
  await A.evaluate(() => { const g = updraft.game; for (let i = 0; i < g.riders.length; i++) if (g.riders.get(i).bot) { g.riders.get(i).alive = false; g.riders.get(i).respawn_at = 1e9; } g.me.m.place(-1500, -40, 37); g.me.yaw = 0; g.me.pitch = 0; g.me.safe_until = 0; });
  await B.evaluate(() => { const g = updraft.game; g.me.m.place(-1300, -40, 37); g.me.yaw = Math.PI; g.me.pitch = 0; g.me.safe_until = 0; });
  const see = (p, x) => wait(p, x => { const g = updraft.game; for (let i = 0; i < g.riders.length; i++) { const r = g.riders.get(i); if (r.remote && !r.bot && r.alive && Math.abs(r.m.x - x) < 25) return true; } return false; }, x);
  ok('Ana sees Ben where he stands', await see(A, -1300)); ok('Ben sees Ana where she stands', await see(B, -1500));
  ok('Ben\'s name shows under the crosshair', await wait(A, () => document.querySelector('#who').textContent === 'Ben'));
  if (shots) { await A.waitForTimeout(500); await A.screenshot({ path: shots + '/duel.png' }); }
  // a headless page gets false mouse travel with each click, so ignore that; the button is real
  await A.bringToFront(); await A.mouse.move(210, 150); await A.evaluate(() => { window.addEventListener('pointermove', e => e.stopImmediatePropagation(), true); updraft.game.me.yaw = updraft.game.me.pitch = 0; });
  for (let i = 0; i < 14 && await B.evaluate(() => updraft.game.me.deaths === 0); i++) { await A.mouse.down(); await A.waitForTimeout(60); await A.mouse.up(); await A.waitForTimeout(220); }
  ok('Ana takes Ben out', await wait(B, () => updraft.game.me.deaths === 1));
  ok('both screens score it', (await Promise.all([A, B].map(p => wait(p, () => updraft.game.score.get(0) === 1)))).every(Boolean) && await A.evaluate(() => updraft.game.me.kills === 1));
  ok('Ben comes back', await wait(B, () => updraft.game.me.alive));
  await B.keyboard.press('Escape'); const t = await B.evaluate(() => updraft.game.left); await B.waitForTimeout(700);
  ok('the match goes on behind the menu', await B.isVisible('#pause') && await B.isHidden('#again') && await B.evaluate(t => updraft.game.left < t - .3, t));
  await A.keyboard.press('Escape'); await A.click('#quit'); ok('the host can leave', await A.isVisible('#menu'));
  ok('Ben becomes host and plays on', await wait(B, () => updraft.room.hosting && updraft.game.referee && updraft.game.riders.length === 3));
  await B.evaluate(() => { updraft.game.left = .05; });
  ok('at the end you can go back to the room', await B.waitForSelector('#back:not(.hide)', { timeout: 8000 }).then(() => true, () => false));
  await B.click('#back'); ok('the room is open again', await wait(B, () => document.querySelector('#room.show') && !document.querySelector('#room-go.hide')));
  await B.click('#room-out'); await B.click('#go-town'); await B.waitForTimeout(500);
  ok('playing alone still works', await B.evaluate(() => updraft.game.riders.length === 8 && !updraft.room));
  ok('no Python error', !(await A.textContent('#error')) && !(await B.textContent('#error')));
  if (await B.textContent('#error')) console.log(await B.textContent('#error'));
  await b.close(); console.log(bad.length ? bad : 'all passed'); process.exit(bad.length ? 1 : 0);
})();

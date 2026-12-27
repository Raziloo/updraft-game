// Map files in real browser pages: picking, keeping, playing, rooms. Needs a running server and a map:
//   node tests/file_test.js <url> <map.bsp or .zip> <SHOWS its name>
const { chromium } = require('playwright');
const [,, url, file, title] = process.argv;
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const bad = [], ok = (n, v) => { console.log(v ? 'ok  ' : 'FAIL', n); if (!v) bad.push(n); };
  const mk = async () => { const cx = await b.newContext({ viewport: { width: 420, height: 300 } });
    await cx.route('**/maps/list.json', r => r.fulfill({ status: 404, body: '' }));                // as on a host without a map folder
    await cx.addInitScript(() => { localStorage.setItem('updraft', JSON.stringify({ v: 2, res: 240, gfx: 0 })); window.requestAnimationFrame = f => setTimeout(() => f(performance.now()), 16);
      for (const k of ['clear', 'drawArrays', 'drawElements', 'drawArraysInstanced', 'drawElementsInstanced', 'blitFramebuffer', 'generateMipmap']) WebGL2RenderingContext.prototype[k] = () => {}; });
    return cx; };
  const open = async cx => { const p = await cx.newPage(); p.on('pageerror', e => bad.push(e.message)); await p.goto(url); await p.waitForSelector('#menu.show', { timeout: 90000 }); return p; };
  const wait = (p, f, a) => p.waitForFunction(f, a, { timeout: 20000, polling: 100 }).then(() => true, () => false);
  const [ca, cb] = [await mk(), await mk()], [A, B] = await Promise.all([open(ca), open(cb)]);
  ok('without a map the button says so', /Your map file/.test(await A.textContent('#go-file')));
  await A.setInputFiles('#pick', { name: 'notes.zip', mimeType: 'application/zip', buffer: Buffer.from('nothing') });
  ok('a wrong file is explained', await wait(A, () => /There is no Counter-Strike/.test(document.querySelector('#file-msg').textContent)));
  await A.setInputFiles('#pick', file);
  ok('the map opens', await wait(A, t => document.querySelector('#file-name').textContent === t, title));
  await A.click('#go-file'); ok('and starts a match', await wait(A, () => updraft.game && updraft.game.own && updraft.game.t > .5));
  await A.keyboard.press('e'); await A.keyboard.press('Escape'); await A.click('#quit');
  await A.selectOption('#c-map', '4'); await A.click('#go-free'); ok('free surf too', await wait(A, () => updraft.game && updraft.game.mode === 'free' && updraft.game.own));
  await A.keyboard.press('Escape'); await A.click('#quit');
  await A.reload(); await A.waitForSelector('#menu.show', { timeout: 90000 });
  ok('it is still there after a reload', await wait(A, t => document.querySelector('#file-name').textContent === t, title));
  await A.click('#mk-room'); await wait(A, () => document.querySelector('#room.show'));
  await B.fill('#code', await A.textContent('#room-code')); await B.click('#join button'); await wait(B, () => document.querySelector('#room.show'));
  await A.selectOption('#r-map', 'file'); await A.selectOption('#r-bots', '2');
  ok('the friend is told which map is missing', await wait(B, t => document.querySelector('#room-wait').textContent.includes(t), title));
  await A.click('#room-go'); ok('the host goes in', await wait(A, () => updraft.game && updraft.game.own)); await B.waitForTimeout(800);
  ok('the friend waits', await B.evaluate(() => !updraft.game));
  await B.setInputFiles('#pick', file); ok('and goes in after opening it', await wait(B, () => updraft.game && updraft.game.own && updraft.game.riders.length === 4));
  ok('both see each other', await wait(A, () => updraft.game.riders.length === 4));
  for (const p of [A, B]) ok('no error', !(await p.textContent('#error')) || console.log(await p.textContent('#error')));
  await b.close(); console.log(bad.length ? bad : 'all passed'); process.exit(bad.length ? 1 : 0);
})();

// Automatic graphics: starts by graphics card, steps down when frames are slow, stays when they are not, keeps old saves' scores.
//   node tests/speed_test.js http://localhost:8011/
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  let bad = 0; const ok = (n, v) => { console.log(v ? 'ok  ' : 'FAIL', n); bad += !v; };
  for (const [card, want] of [['ANGLE (Intel, Intel(R) UHD Graphics 620)', 3], ['ANGLE (NVIDIA GeForce RTX 3060)', 0], ['Google SwiftShader', 5]]) {
    const p = await b.newPage({ viewport: { width: 320, height: 200 } });
    await p.addInitScript(card => { localStorage.setItem('updraft', JSON.stringify({ gfx: 2, res: 3, best2: 41.5 })); window.requestAnimationFrame = () => 0;
      const G = WebGL2RenderingContext.prototype, get = G.getParameter; G.getParameter = function (k) { return k === 37446 ? card : get.call(this, k); }; }, card);
    await p.goto(process.argv[2]); await p.waitForSelector('#menu.show', { timeout: 60000 });
    const at = (ms, n) => p.evaluate(([ms, n]) => { updraft.pace(); for (let i = 0; i < n; i++) updraft.measure(ms, 5); return [updraft.cfg.get('step'), updraft.ren.quality, updraft.ren.scale, updraft.cfg.get('best2')]; }, [ms, n]);
    let r = await at(16.7, 200); ok(`${card} starts at step ${want}`, r[0] === want);
    ok('old records are kept', r[3] === 41.5);
    if (want === 0) {
      r = await at(16.7, 2000); ok('fast frames change nothing', r[0] === 0);
      r = await at(25, 90); ok('slow frames go one step down', r[0] === 1);
      r = await at(50, 45); ok('very slow frames go two', r[0] === 3 && r[1] === 0);
      r = await at(50, 2000); ok('ends at the lightest step', r[0] === 5 && r[2] === .5);
      ok('the menu shows the speed', /20 frames a second/.test(await p.textContent('#perf')));
      await p.evaluate(() => { document.getElementById('c-gfx').value = '2'; document.getElementById('c-gfx').dispatchEvent(new Event('change')); });
      r = await at(50, 500); ok('a chosen setting is left alone', r[1] === 2 && r[2] === 1);
    }
    await p.close();
  }
  await b.close(); process.exit(bad ? 1 : 0);
})();

// Loads the Python runtime, copies the game's .py files into it and starts app.main().
// Everything after that, including rendering and input, is Python (see py/).
const say = (t, k) => { document.getElementById('load-t').textContent = t;
  if (k) document.getElementById('bar').style.transform = `scaleX(${k})`; };
const MODULES = ['physics', 'world', 'town', 'pilot', 'bsp', 'game', 'netplay', 'arsenal', 'soldier', 'surfaces', 'render', 'audio', 'app'];

// The two big runtime files: size and SHA-256. A damaged one makes Python quit without a reason, so each is
// checked on arrival and fetched again, past the browser's cache, if it is not whole.
const BIG = {
  'pyodide.asm.wasm': [9597892, 'e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329'],
  'python_stdlib.js': [7651953, '35a93025ee8a966666df591f9e39b23f09525c01e7a3ea74da068814d7b1cb90'],
};
const TOTAL = 17249845, plain = window.fetch.bind(window), got = {};
const progress = () => { const n = Object.values(got).reduce((a, b) => a + b, 0);
  say(`Fetching the Python runtime, ${(n / 1e6).toFixed(1)} of ${(TOTAL / 1e6).toFixed(0)} MB`, Math.min(.85, .85 * n / TOTAL)); };
// Python wants its library as one zip file, so make that here, uncompressed, from the plain text.
const CRC = Uint32Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? n >>> 1 ^ 0xEDB88320 : n >>> 1; return n; });
function bundle(data) {
  const enc = new TextEncoder(), out = [], index = []; let at = 0, count = 0, dir = 0;
  const words = (...w) => { const b = new DataView(new ArrayBuffer(w.reduce((n, [k]) => n + k, 0))); let i = 0;
    for (const [k, v] of w) { k === 2 ? b.setUint16(i, v, true) : b.setUint32(i, v, true); i += k; } return new Uint8Array(b.buffer); };
  for (const [path, source] of JSON.parse(new TextDecoder().decode(data).replace('export default', ''))) {
    const name = enc.encode(path), body = enc.encode(source); let c = -1;
    for (let i = 0; i < body.length; i++) c = CRC[(c ^ body[i]) & 255] ^ c >>> 8;
    // version, flags (names in UTF-8), method (stored), time, date (1 Jan 1980), checksum, sizes, name length, extra length
    const same = [[2, 20], [2, 2048], [2, 0], [2, 0], [2, 33], [4, ~c >>> 0], [4, body.length], [4, body.length], [2, name.length], [2, 0]];
    const head = words([4, 0x04034b50], ...same), entry = words([4, 0x02014b50], [2, 20], ...same, [2, 0], [2, 0], [2, 0], [4, 0], [4, at]);
    out.push(head, name, body); index.push(entry, name);
    at += head.length + name.length + body.length; dir += entry.length + name.length; count++;
  }
  return new Blob([...out, ...index, words([4, 0x06054b50], [2, 0], [2, 0], [2, count], [2, count], [4, dir], [4, at], [2, 0])]);
}
async function whole(name, url) {
  const [size, sum] = BIG[name]; let why = '';
  for (let k = 0; k < 3; k++) {
    if (k) await new Promise(r => setTimeout(r, 700 * k));
    try {
      const r = await plain(url, k ? { cache: 'reload' } : {});
      const parts = []; let n = 0;
      if (r.body) for (const rd = r.body.getReader(); ;) { const { done, value } = await rd.read(); if (done) break;
        parts.push(value); got[name] = n += value.length; progress(); }
      const data = new Uint8Array(await new Blob(parts).arrayBuffer());
      // plain http pages cannot compute the sum; the size and first bytes must do there
      const good = data.length === size && (crypto.subtle
        ? [...new Uint8Array(await crypto.subtle.digest('SHA-256', data))].map(b => b.toString(16).padStart(2, '0')).join('') === sum
        : (name.endsWith('js') ? data[0] === 101 : data[0] === 0 && data[1] === 97));
      if (r.ok && good) return name.endsWith('wasm') ? new Response(data, { headers: { 'Content-Type': 'application/wasm' } }) : new Response(bundle(data));
      const page = /^\s*</.test(new TextDecoder().decode(data.subarray(0, 60)));
      why = `status ${r.status}, ${data.length} of ${size} bytes, ${r.headers.get('content-type') || 'no type'}${page ? ', a web page came instead' : ''}`;
    } catch (e) { why = String(e?.message || e); }
    got[name] = 0;
  }
  throw Error(`DAMAGED ${name}: ${why}`);
}
// Map files: picked by the player, kept in this browser for next time, or offered by the office server from web/maps.
const kept = (mode, f) => new Promise((ok, no) => { const o = indexedDB.open('updraft-maps', 1);
  o.onupgradeneeded = () => o.result.createObjectStore('files'); o.onerror = () => no(o.error);
  o.onsuccess = () => { const t = o.result.transaction('files', mode), r = f(t.objectStore('files'));
    t.oncomplete = () => { o.result.close(); ok(r?.result); }; t.onerror = t.onabort = () => no(t.error); }; });
async function mapFiles() {
  const pick = document.getElementById('pick'), msg = t => { document.getElementById('file-msg').textContent = t; document.getElementById('net-msg').textContent = ''; };
  const give = (name, data, saved) => updraft.opened(name, data, saved);
  for (const i of [1, 2]) document.getElementById('pick-' + i).onclick = () => pick.click();
  pick.onchange = async () => {
    const files = [...pick.files]; pick.value = '';
    // surface pictures first, so that a map opened with them is built once
    for (const f of files.sort((a, b) => /\.wad$/i.test(b.name) - /\.wad$/i.test(a.name))) {
      if (f.size > 128e6) { msg(`${f.name} is too large.`); continue; }
      const data = new Uint8Array(await f.arrayBuffer()), why = give(f.name, data, false);
      if (why) msg(why);
      else await kept('readwrite', s => { if (!/\.wad$/i.test(f.name)) for (const k of ['map']) s.delete(k); s.put([f.name, data], /\.wad$/i.test(f.name) ? 'wad ' + f.name : 'map'); }).catch(() => {});
    }
  };
  try {
    const list = window.claude?.use ? [] : await plain('maps/list.json').then(r => r.ok ? r.json() : []).catch(() => []);
    for (const n of list) give(n, new Uint8Array(await (await plain('maps/' + encodeURIComponent(n))).arrayBuffer()), true);
    for (const [n, data] of await kept('readonly', s => s.getAll()) || []) if (!list.includes(n)) give(n, data, true);
  } catch (e) { console.warn('kept maps:', e); }
}
let broken = null;                                       // Pyodide hides this error behind its own
window.fetch = (u, o) => {
  const url = String(u.url || u), name = Object.keys(BIG).find(n => new URL(url, location.href).pathname.endsWith('/' + n));
  return name ? whole(name, url).catch(e => { broken ??= e; throw e; }) : plain(u, o);
};

// no extra packages are loaded, so Pyodide's package list can be empty
const LOCK = {"info": {"abi_version": "2026_0", "arch": "wasm32", "platform": "emscripten_5_0_3", "python": "3.14.2"}, "packages": {}};
// some hosts refuse .py files: the same sources are also in one script
const packed = async m => (await import('./game.js')).default.find(([n]) => n === `${m}.py`)[1];

// what went wrong, in words a player can act on
const HELP = [
  [/DAMAGED/, 'Part of the game arrived damaged or was blocked on the way, three times in a row.', ['Reload once. If it happens again, it is most likely the network or the website, not your computer.', 'Company networks and security programs sometimes block or replace downloads. Ask your IT team to allow this page, or ask them which way of playing is fine.', 'Someone in the office can run the office copy of the game: then nothing has to be downloaded from the internet.']],
  [/NO-3D/, 'This browser has 3D graphics (WebGL 2) turned off.', ['Open the browser\'s settings, search for "graphics acceleration" or "hardware acceleration", turn it on and restart the browser.', 'Update the browser, or try the newest Chrome, Edge or Firefox.', 'On a remote desktop or a virtual machine it may not work at all.']],
  [/SHADER|BUFFERS|context lost/i, 'The graphics card or its driver could not set up the game.', ['Close other tabs and games, then reload.', 'Update the browser and the graphics driver.', 'Try another browser: Chrome, Edge or Firefox.']],
  [/fetch|network|import|\.py: \d|load/i, 'Some of the game\'s files did not arrive.', ['Check the connection and reload.', 'Turn off ad or script blockers for this page.', 'Playing from the office computer? Make sure server.py is still running there.']],
  [/wasm|WebAssembly|SyntaxError|CompileError|LinkError/i, 'This browser is too old for the game, or blocks WebAssembly.', ['Update it, or use the newest Chrome, Edge or Firefox.']],
  [/memory|Maximum call|allocation/i, 'The browser ran out of memory.', ['Close other tabs and reload.']],
  [/./s, 'Something unexpected went wrong.', ['Reload the page, or try another browser.']],
];
const fail = e => {
  e = broken || e;
  console.error(e);
  let card = 'none';
  try { const gl = document.createElement('canvas').getContext('webgl2'), x = gl?.getExtension('WEBGL_debug_renderer_info');
    if (gl) card = gl.getParameter(x ? x.UNMASKED_RENDERER_WEBGL : gl.RENDERER); } catch {}
  const text = String(e?.message || e), [, why, tips] = HELP.find(h => h[0].test(text)) || HELP.at(-1);
  const put = (tag, t, to) => { const n = document.createElement(tag); n.textContent = t; to.append(n); return n; };
  const box = document.getElementById('load'); box.textContent = ''; box.classList.add('bad');
  put('h2', 'The game could not start', box); put('p', why, box);
  const ul = put('ul', '', box); tips.forEach(t => put('li', t, ul));
  put('button', 'Reload', box).onclick = () => location.reload();
  put('p', 'Still stuck? Send this to whoever shared the game:', box);
  const d = put('pre', `${text.trim().slice(-600)}\n\nGraphics: ${card}\nBrowser: ${navigator.userAgent}\nPage: ${location.protocol} secure ${isSecureContext}`, box); d.id = 'why';
};
addEventListener('unhandledrejection', e => { if (document.getElementById('load') && !document.querySelector('#load.bad')) fail(e.reason); });

try {
  const probe = document.createElement('canvas').getContext('webgl2');      // before the big download
  if (!probe) throw Error('NO-3D');
  probe.getExtension('WEBGL_lose_context')?.loseContext();
  say('Fetching the Python runtime', .02);
  await import('./net.js');
  const { loadPyodide } = await import('./pyodide/pyodide.mjs');
  const [py, ...src] = await Promise.all([
    loadPyodide({ indexURL: new URL('./pyodide/', location.href).href, stdLibURL: new URL('./pyodide/python_stdlib.js', location.href).href, lockFileContents: LOCK }),
    ...MODULES.map(m => plain(`py/${m}.py`).then(r => r.ok ? r.text() : Promise.reject()).catch(() => packed(m)))]);
  say('Building the town', .92);
  await new Promise(r => setTimeout(r, 30));
  py.FS.mkdirTree('/game');
  MODULES.forEach((m, i) => py.FS.writeFile(`/game/${m}.py`, src[i]));
  window.updraft = py.runPython("import sys; sys.path.insert(0, '/game'); import app; app.main()");
  document.getElementById('menu').classList.add('show');
  mapFiles();
  document.getElementById('load').remove();
} catch (e) { fail(e); }

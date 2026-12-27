// Carries room states between players. netplay.py decides what they mean.
// On claude.ai it uses the page's live rooms; anywhere else, the WebSocket at /rooms on the server that sent the page.
const MIN = 60000, hosted = !!window.claude?.use;
const live = hosted ? window.claude.use('room').catch(() => null) : null;
let turn = 0, quit = () => {}, news = new Map();

const net = window.net = {
  state: 'idle', why: '', me: '', url: '', hosted,      // idle, joining, on, lost
  join(code) {
    net.leave(); const my = turn;
    Object.assign(net, { state: 'joining', why: '', me: '' });
    const fail = why => { if (my !== turn) return; quit(); quit = () => {}; net.state = 'lost'; net.why = why; };
    (hosted ? viaClaude : viaServer)(code.toLowerCase(), () => my === turn, fail);
  },
  send() {},
  last: '',
  take() { const a = [...news]; news = new Map(); return JSON.stringify(a); },
  leave() { turn++; quit(); quit = () => {}; news = new Map(); net.send = () => {}; net.state = 'idle'; },
};

// the game stops in a hidden tab, so keep the line open from here
setInterval(() => { if (document.hidden && net.state === 'on' && net.last) net.send(net.last); }, 10000);

async function viaClaude(code, current, fail) {
  const wait = new Promise(r => setTimeout(r, MIN, null));
  const lobby = await Promise.race([live, wait]);
  if (!current()) return;
  if (!lobby) return fail('Rooms are only open to people who are signed in to Claude and were invited to this page by name. A public link is not enough.');
  try {
    const room = await lobby.join('updraft-' + code);
    if (!current()) return room.leave();
    let down = 0;
    const gone = () => fail('The connection to the room was lost.');
    const offP = room.onPeers(ch => {
      if (!current()) return;
      const me = ch.peers.find(p => p.sameTab);
      if (me && net.state === 'joining') { net.me = me.peer; net.state = 'on'; }
      for (const p of [...ch.joined, ...ch.updated]) if (!p.sameTab && p.kind === 'viewer' && p.presence.s) news.set(p.peer, p.presence.s);
      for (const p of ch.left) news.set(p.peer, null);
    }, gone);
    const offC = room.onConnection(up => { clearTimeout(down); if (!up) down = setTimeout(gone, 10000); }, gone);
    quit = () => { clearTimeout(down); offP(); offC(); room.leave().catch(() => {}); };
    net.send = text => { net.last = text; room.presence({ s: JSON.parse(text) }).catch(() => {}); };
  } catch (e) {
    fail(e?.code === 'not_permitted' || e?.code === 'not_granted' ? 'Your account cannot use rooms on this page.' : 'The room did not answer. Try again.');
  }
}

function viaServer(code, current, fail) {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/rooms?code=${code}`);
  quit = () => { ws.onclose = null; ws.close(); };
  ws.onmessage = e => {
    if (!current()) return;
    const d = JSON.parse(e.data);
    // opened by a public link or a name: that same address is the one friends need, not this computer's network address
    if (d.me) { net.me = d.me; net.url = /^(localhost|127\.|\[::1\])/.test(location.hostname) ? d.url : location.origin; net.state = 'on'; }
    for (const [id, s] of d.news || []) news.set(id, s);
  };
  ws.onclose = () => fail(net.state === 'on' ? 'The connection to the room was lost.' : 'This copy of the game has no room server.');
  net.send = text => { net.last = text; if (ws.readyState === 1 && ws.bufferedAmount < 60000) ws.send(text); };
}

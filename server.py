#!/usr/bin/env python3
"""Serves Updraft and its rooms. Needs only the standard library.

    py server.py [port]            for this computer and its own network
    py server.py [port] online     also opens a public link, so a friend anywhere on the internet can join
"""
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOMS, LOCK = {}, threading.Lock()       # room code -> set of players
MOST_BYTES, MOST_PLAYERS = 4096, 16
PUBLIC = ['']                            # the public link, once it is open


def address():
    """This computer's address on the office network. Nothing is sent: connecting a UDP socket only picks a route."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('10.255.255.255', 1))
            return s.getsockname()[0]
        except OSError:
            return 'localhost'


class Player:
    """One WebSocket. Only the newest state of each other player waits here, so a slow line falls behind nobody."""
    def __init__(self, sock):
        self.id, self.sock, self.state = secrets.token_hex(4), sock, None
        self.news, self.ready, self.open = {}, threading.Condition(), True

    def tell(self, who, state):
        with self.ready:
            self.news[who] = state
            self.ready.notify()

    def frame(self, data, kind=1):
        n = len(data)
        head = bytes([128 | kind, n]) if n < 126 else bytes([128 | kind, 126]) + n.to_bytes(2, 'big') if n < 65536 else \
            bytes([128 | kind, 127]) + n.to_bytes(8, 'big')
        self.sock.sendall(head + data)

    def writer(self):
        try:
            while True:
                with self.ready:
                    while self.open and not self.news:
                        self.ready.wait()
                    if not self.open:
                        return
                    news, self.news = self.news, {}
                self.frame(b'{"news":[' + b','.join(b'["%s",%s]' % (k.encode(), v or b'null') for k, v in news.items()) + b']}')
        except OSError:
            self.close()

    def close(self):
        with self.ready:
            self.open = False
            self.ready.notify()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.mjs': 'text/javascript',
                      '.js': 'text/javascript', '.wasm': 'application/wasm', '.py': 'text/plain; charset=utf-8'}

    def end_headers(self):
        # the runtime never changes; the game's own files may
        self.send_header('Cache-Control', 'max-age=604800' if '/pyodide/' in self.path else 'no-cache')
        super().end_headers()

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == '/maps/list.json':                    # map files that this computer offers to everybody
            names = sorted(p.name for p in (Path(self.directory) / 'maps').glob('*') if p.suffix.lower() in ('.bsp', '.wad', '.zip'))
            data = json.dumps(names).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        m = re.fullmatch(r'/rooms\?code=([a-z]{5})', self.path)
        if not m:
            return super().do_GET()
        key, host = self.headers.get('Sec-WebSocket-Key'), self.headers.get('Host', '')
        # only this page may connect; behind the public link the page's own name can arrive as X-Forwarded-Host
        origin = self.headers.get('Origin', '').partition('://')[2]
        if not key or not origin or origin not in (host, self.headers.get('X-Forwarded-Host', host)):
            return self.send_error(400)
        self.close_connection = True
        accept = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
        self.wfile.write(('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                          f'Sec-WebSocket-Accept: {accept}\r\n\r\n').encode())
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connection.settimeout(150)                     # pages check in, even hidden ones
        self.play(m[1], Player(self.connection))

    def play(self, code, me):
        with LOCK:
            room = ROOMS.setdefault(code, set())
            if len(room) >= MOST_PLAYERS:
                return
            room.add(me)
            for p in room:
                if p.state:
                    me.news[p.id] = p.state
        try:
            port = self.server.server_address[1]
            me.frame(json.dumps({'me': me.id, 'url': PUBLIC[0] or f'http://{address()}:{port}'}).encode())
            threading.Thread(target=me.writer, daemon=True).start()
            for text in self.messages(me):
                me.state = json.dumps(json.loads(text), separators=(',', ':')).encode()
                with LOCK:
                    for p in room:
                        if p is not me:
                            p.tell(me.id, me.state)
        except (OSError, ValueError, EOFError):
            pass
        finally:
            me.close()
            with LOCK:
                room.discard(me)
                for p in room:
                    p.tell(me.id, None)
                if not room:
                    ROOMS.pop(code, None)

    def messages(self, me):
        """Text messages from the browser, until it leaves."""
        def read(n):
            b = self.rfile.read(n)
            if len(b) < n:
                raise EOFError
            return b
        while True:
            a, b = read(2)
            n, kind = b & 127, a & 15
            if n == 126:
                n = int.from_bytes(read(2), 'big')
            if n > MOST_BYTES or not b & 128 or not a & 128:       # too long, unmasked or in pieces: not our page
                return
            mask, data = read(4), read(n)
            data = bytes(c ^ mask[i & 3] for i, c in enumerate(data))
            if kind == 8:
                return
            if kind == 1:
                yield data.decode()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):       # a closed tab is no news
            super().handle_error(request, client_address)


def tunnel(port):
    """Opens a public https link to this server and prints it. Uses cloudflared if it is installed,
    otherwise the ssh that comes with Windows, macOS and Linux (through localhost.run). Runs until the server stops."""
    # a window opened before cloudflared was installed does not have it on its path yet, so look where Windows puts it
    exe = shutil.which('cloudflared') or next((str(p) for p in (Path(os.environ.get(v, '')) / 'cloudflared' / 'cloudflared.exe'
                                                for v in ('ProgramFiles(x86)', 'ProgramFiles')) if p.is_file()), None)
    if exe:
        cmd, pattern = [exe, 'tunnel', '--protocol', 'http2', '--url', f'http://127.0.0.1:{port}'], r'https://[a-z0-9-]+\.trycloudflare\.com'
    elif shutil.which('ssh'):
        cmd = ['ssh', '-T', '-o', 'StrictHostKeyChecking=accept-new', '-o', 'ServerAliveInterval=30',
               '-o', 'ExitOnForwardFailure=yes', '-R', f'80:127.0.0.1:{port}', 'nokey@localhost.run']
        pattern = r'https://[a-z0-9.-]+\.lhr\.life'
    else:
        print('No way to open a public link: install cloudflared (winget install Cloudflare.cloudflared).', flush=True)
        return
    print('Opening a public link, a few seconds...', flush=True)
    if not exe:
        print('  Note: without cloudflared the link goes through the free localhost.run service, which is very slow\n'
              '  (measured: 1.5 s delay, 2 KB a second). For real play install it once: winget install Cloudflare.cloudflared',
              flush=True)
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors='replace')
    except OSError as e:
        print('The public link could not be opened:', e, flush=True)
        return
    seen, found, tail = None, None, []
    for line in proc.stdout:
        tail = (tail + [line.rstrip()])[-8:]
        m = re.search(pattern, line)
        if m:
            found = m[0]
        # cloudflared names the link some seconds before it is connected; a link shown too early answers with an error
        if found and found != seen and (not exe or 'Registered tunnel connection' in line):
            seen = PUBLIC[0] = found
            print(f'\n  ============================================================\n'
                  f'   ONLINE. Send this link to your friend:\n\n     {seen}\n\n'
                  f'   You yourself play at http://localhost:{port} (faster for you, same rooms).\n'
                  f'   Then one of you creates a room and the other types its code.\n'
                  f'   The link works while this window stays open; next time it will be a new one.\n'
                  f'  ============================================================\n', flush=True)
    print('The public link closed.' + ('' if seen else ' It never opened:\n  ' + '\n  '.join(tail)), flush=True)


if __name__ == '__main__':
    args = sys.argv[1:]
    online = 'online' in args
    port = next((int(a) for a in args if a.isdigit()), 8000)
    print(f'Updraft is running.\n  On this computer:        http://localhost:{port}\n'
          f'  Friends on your network: http://{address()}:{port}\nCtrl+C stops it.', flush=True)
    if online:
        threading.Thread(target=tunnel, args=(port,), daemon=True).start()
    try:
        Server(('', port), partial(Handler, directory=str(Path(__file__).parent / 'web'))).serve_forever()
    except KeyboardInterrupt:
        pass

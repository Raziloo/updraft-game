"""Makes the two script files that let the game run where a host serves only pages, scripts and WebAssembly.
  python3 tools/pack.py                       web/game.js from web/py/*.py   (run after every change to the game)
  python3 tools/pack.py python_stdlib.zip     also web/pyodide/python_stdlib.js from Pyodide's own zip"""
import hashlib, json, pathlib, sys, zipfile
WEB = pathlib.Path(__file__).resolve().parent.parent / 'web'
# never used by a game in a browser: other programs' parts, terminals, databases, servers, processes
SKIP = ('_pyrepl/', '__phello__/', 'sqlite3/', 'multiprocessing/', 'wsgiref/', 'xmlrpc/', 'unittest/', 'xml/', 'ctypes/macholib/',
        'pydoc_data/', 'pydoc.py', 'doctest.py', 'pdb.py', 'tarfile.py', 'mailbox.py', 'imaplib.py', 'smtplib.py', 'ftplib.py',
        'poplib.py', 'turtle.py', 'pickletools.py', 'optparse.py', 'profile.py', 'cProfile.py', 'pstats.py', 'trace.py', 'zipapp.py')


def script(rows):
    return ('export default [\n' + ',\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n]\n').encode()


if __name__ == '__main__':
    (WEB / 'game.js').write_bytes(script([[p.name, p.read_text()] for p in sorted((WEB / 'py').glob('*.py'))]))
    if len(sys.argv) > 1:
        z = zipfile.ZipFile(sys.argv[1])
        data = script([[n, z.read(n).decode()] for n in z.namelist() if n.endswith('.py') and not n.startswith(SKIP)])
        (WEB / 'pyodide/python_stdlib.js').write_bytes(data)
        print('put into web/boot.js:', len(data), hashlib.sha256(data).hexdigest())

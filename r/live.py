#!/usr/bin/env python3
"""Receptor de registro en directo.
POST /usk/live  (cabecera X-Usk-Token)  cuerpo {at, curso, v, cols, s:[nuevas], ev:[nuevos]} -> se añade al fichero de esa regata
GET  /usk/live?tok=...&since=N          -> regata actual completa (o muestras con s > N)
GET  /usk/list?tok=...                  -> regatas guardadas
Solo stdlib. Escucha en 127.0.0.1; nginx pone HTTPS delante."""
import json, os, re, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

TOKEN = os.environ.get('USK_TOKEN', '')
DIR = os.environ.get('USK_DIR', '/var/lib/usk-live')
PORT = int(os.environ.get('USK_PORT', '8099'))
ORIGIN = os.environ.get('USK_ORIGIN', '*')
MAX_BODY = 2_000_000
os.makedirs(DIR, exist_ok=True)

def fname(at):
    return os.path.join(DIR, re.sub(r'[^0-9A-Za-z]', '', str(at))[:20] + '.jsonl')

def load(path, since=None):
    out = {'s': [], 'ev': []}
    with open(path) as f:
        for line in f:
            try: d = json.loads(line)
            except Exception: continue
            for k in ('at', 'curso', 'v', 'cols', 't0'):
                if k in d: out[k] = d[k]
            out['s'] += [x for x in d.get('s', []) if since is None or (x and x[0] > since)]
            out['ev'] += [x for x in d.get('ev', []) if since is None or (x and x[0] > since)]
    return out

class H(BaseHTTPRequestHandler):
    def cors(self):
        self.send_header('Access-Control-Allow-Origin', ORIGIN)
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Usk-Token')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
    def reply(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.cors()
        self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(b)
    def ok_tok(self, q):
        t = self.headers.get('X-Usk-Token') or (q.get('tok') or [''])[0]
        return bool(TOKEN) and t == TOKEN
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.end_headers()
    def do_POST(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if not u.path.endswith('/live'): return self.reply(404, {'err': 'ruta'})
        if not self.ok_tok(q): return self.reply(403, {'err': 'clave'})
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > MAX_BODY: return self.reply(413, {'err': 'tamaño'})
        try: d = json.loads(self.rfile.read(n))
        except Exception: return self.reply(400, {'err': 'json'})
        if not d.get('at'): return self.reply(400, {'err': 'sin at'})
        d['rx'] = time.time()
        p = fname(d['at'])
        with open(p, 'a') as f: f.write(json.dumps(d, ensure_ascii=False) + '\n')
        with open(os.path.join(DIR, 'actual.txt'), 'w') as f: f.write(os.path.basename(p))
        self.reply(200, {'ok': True, 'n': len(d.get('s', []))})
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if not self.ok_tok(q): return self.reply(403, {'err': 'clave'})
        if u.path.endswith('/list'):
            fs = sorted(x for x in os.listdir(DIR) if x.endswith('.jsonl'))
            return self.reply(200, [{'f': x, 'kb': os.path.getsize(os.path.join(DIR, x)) // 1024} for x in fs[-30:]])
        if u.path.endswith('/live'):
            f = (q.get('f') or [''])[0]
            if not f:
                try: f = open(os.path.join(DIR, 'actual.txt')).read().strip()
                except Exception: return self.reply(404, {'err': 'nada aún'})
            p = os.path.join(DIR, os.path.basename(f))
            if not os.path.exists(p): return self.reply(404, {'err': 'no existe'})
            since = (q.get('since') or [None])[0]
            d = load(p, float(since) if since else None); d['f'] = os.path.basename(p); d['edad_s'] = round(time.time() - os.path.getmtime(p), 1)
            return self.reply(200, d)
        self.reply(404, {'err': 'ruta'})
    def log_message(self, *a): pass

if __name__ == '__main__':
    if not TOKEN: raise SystemExit('Falta USK_TOKEN')
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()

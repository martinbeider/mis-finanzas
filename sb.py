"""Acceso a Supabase desde GitHub Actions (clave service_role, que saltea RLS). Solo librería estándar."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ.get('SUPABASE_URL', '').rstrip('/')
KEY = os.environ.get('SUPABASE_SERVICE_KEY', '')
UA = 'MisFinanzas/1.0 (+github actions)'


def _req(method, url, body=None, headers=None, retries=3):
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        h['Content-Type'] = 'application/json'
    for i in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h), timeout=40) as r:
                txt = r.read().decode('utf-8')
                return json.loads(txt) if txt.strip() else None
        except urllib.error.HTTPError as e:
            msg = e.read().decode('utf-8', 'replace')[:400]
            if e.code in (429, 500, 502, 503, 504) and i < retries - 1:
                time.sleep(3 * (i + 1)); continue
            raise RuntimeError(f'{method} {url} -> {e.code}: {msg}')
        except urllib.error.URLError as e:
            if i < retries - 1:
                time.sleep(3 * (i + 1)); continue
            raise RuntimeError(f'{method} {url} -> {e}')


def get_json(url, headers=None):
    """GET de una API pública (precios). Devuelve JSON o lanza RuntimeError."""
    return _req('GET', url, headers=headers)


def get_text(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 ' + UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read().decode('utf-8', 'replace')


def _sb(method, path, body=None, prefer=None):
    if not URL or not KEY:
        raise SystemExit('Faltan los secrets SUPABASE_URL y SUPABASE_SERVICE_KEY en GitHub.')
    h = {'apikey': KEY}
    if KEY.startswith('eyJ'):  # claves viejas (JWT); las nuevas sb_secret_ van solo en apikey
        h['Authorization'] = f'Bearer {KEY}'
    if prefer:
        h['Prefer'] = prefer
    return _req(method, f'{URL}{path}', body, h)


def _q(**kw):
    return urllib.parse.urlencode(kw, safe=',.*()')


# ---------- mercado ----------
def market_coll(coll):
    rows = _sb('GET', f'/rest/v1/market_docs?{_q(select="path,data,version", coll=f"eq.{coll}", limit=5000)}') or []
    return {r['path'].rsplit('/', 1)[1]: r['data'] for r in rows}


def market_get(path):
    rows = _sb('GET', f'/rest/v1/market_docs?{_q(select="data", path=f"eq.{path}")}') or []
    return rows[0]['data'] if rows else None


def market_put(docs):
    """docs: {path: data}. Reemplaza cada documento entero."""
    rows = [{'path': p, 'coll': p.rsplit('/', 1)[0], 'data': d} for p, d in docs.items()]
    for i in range(0, len(rows), 200):
        _sb('POST', '/rest/v1/market_docs?on_conflict=path', rows[i:i + 200], 'resolution=merge-duplicates,return=minimal')


# ---------- datos personales ----------
def user_coll(coll, owner=None):
    """Devuelve [(owner, id, data)] de una colección de todos los usuarios (o de uno)."""
    kw = {'select': 'owner,path,data', 'coll': f'eq.{coll}', 'limit': 10000}
    if owner:
        kw['owner'] = f'eq.{owner}'
    rows = _sb('GET', f'/rest/v1/user_docs?{_q(**kw)}') or []
    return [(r['owner'], r['path'].rsplit('/', 1)[1], r['data']) for r in rows]


def user_get(owner, path):
    rows = _sb('GET', f'/rest/v1/user_docs?{_q(select="data", owner=f"eq.{owner}", path=f"eq.{path}")}') or []
    return rows[0]['data'] if rows else None


def user_put(owner, docs):
    rows = [{'owner': owner, 'path': p, 'coll': p.rsplit('/', 1)[0], 'data': d} for p, d in docs.items()]
    for i in range(0, len(rows), 200):
        _sb('POST', '/rest/v1/user_docs?on_conflict=owner,path', rows[i:i + 200], 'resolution=merge-duplicates,return=minimal')


def users():
    """[{id, email}] de todos los usuarios (API de administración de Auth)."""
    out, page = [], 1
    while True:
        r = _sb('GET', f'/auth/v1/admin/users?page={page}&per_page=200') or {}
        lst = r.get('users') if isinstance(r, dict) else r
        if not lst:
            break
        out += [{'id': u['id'], 'email': u.get('email')} for u in lst]
        if len(lst) < 200:
            break
        page += 1
    return out


def deep_merge(a, b):
    o = dict(a or {})
    for k, v in (b or {}).items():
        o[k] = deep_merge(o.get(k), v) if isinstance(v, dict) and isinstance(o.get(k), dict) else v
    return o

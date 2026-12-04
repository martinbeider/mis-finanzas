#!/usr/bin/env python3
"""Actualización diaria de precios (gratis, en GitHub Actions).

Fuentes públicas:
- data912.com   CEDEARs, acciones, bonos y ON de BYMA (precio en ARS) + velas diarias
- dolarapi.com  dólar MEP (bolsa), CCL y oficial
- argentinadatos.com  valor de cuotaparte de FCI, inflación (INDEC/BCRA) y TNA de plazo fijo
- coingecko.com  cripto en USD
- stooq.com     S&P 500

Escribe en Supabase (market_docs): precios/actual, precios/h-AAAA-MM-DD, macro/ipc y velas/<TICKER>.
Uso: python3 scripts/precios.py [--dry]   (--dry: no escribe, solo muestra)
"""
import datetime
import json
import math
import os
import re
import statistics
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
import sb  # noqa: E402

DRY = '--dry' in sys.argv
AR = datetime.timezone(datetime.timedelta(hours=-3))
NOW = datetime.datetime.now(AR)
HOY = NOW.date().isoformat()
NOW_ISO = NOW.isoformat(timespec='seconds')
ROOT = os.path.join(os.path.dirname(__file__), '..')
log = lambda *a: print(*a, flush=True)  # noqa: E731

SECTORES = {  # mismo mapa que el radar (GICS)
    'SPY': 'ETF / índice', 'QQQ': 'ETF / índice', 'GLD': 'ETF / índice', 'DIA': 'ETF / índice', 'IWM': 'ETF / índice', 'EEM': 'ETF / índice', 'XLE': 'ETF / índice', 'ARKK': 'ETF / índice',
    'AAPL': 'Tecnología', 'MSFT': 'Tecnología', 'NVDA': 'Tecnología', 'AVGO': 'Tecnología', 'TSM': 'Tecnología', 'ASML': 'Tecnología', 'AMD': 'Tecnología', 'INTC': 'Tecnología', 'ORCL': 'Tecnología', 'CRM': 'Tecnología', 'ADBE': 'Tecnología', 'QCOM': 'Tecnología', 'IBM': 'Tecnología', 'PLTR': 'Tecnología',
    'GOOGL': 'Comunicaciones', 'GOOG': 'Comunicaciones', 'META': 'Comunicaciones', 'NFLX': 'Comunicaciones', 'DIS': 'Comunicaciones', 'T': 'Comunicaciones', 'VZ': 'Comunicaciones', 'SPOT': 'Comunicaciones',
    'AMZN': 'Consumo discrecional', 'TSLA': 'Consumo discrecional', 'MELI': 'Consumo discrecional', 'MCD': 'Consumo discrecional', 'BABA': 'Consumo discrecional', 'NKE': 'Consumo discrecional', 'SBUX': 'Consumo discrecional', 'HD': 'Consumo discrecional', 'DESP': 'Consumo discrecional',
    'KO': 'Consumo básico', 'PEP': 'Consumo básico', 'PG': 'Consumo básico', 'WMT': 'Consumo básico', 'COST': 'Consumo básico', 'CRES': 'Consumo básico',
    'JNJ': 'Salud', 'LLY': 'Salud', 'UNH': 'Salud', 'ABBV': 'Salud', 'PFE': 'Salud', 'MRK': 'Salud',
    'JPM': 'Financiero', 'BRKB': 'Financiero', 'V': 'Financiero', 'MA': 'Financiero', 'NU': 'Financiero', 'GS': 'Financiero', 'BAC': 'Financiero', 'C': 'Financiero', 'PYPL': 'Financiero', 'GGAL': 'Financiero', 'BMA': 'Financiero', 'SUPV': 'Financiero', 'BBAR': 'Financiero', 'VALO': 'Financiero', 'BYMA': 'Financiero',
    'XOM': 'Energía', 'CVX': 'Energía', 'VIST': 'Energía', 'YPFD': 'Energía', 'YPF': 'Energía', 'TGSU2': 'Energía', 'TGNO4': 'Energía', 'PAMP': 'Servicios públicos', 'CEPU': 'Servicios públicos', 'EDN': 'Servicios públicos', 'TRAN': 'Servicios públicos',
    'CAT': 'Industria', 'BA': 'Industria', 'GE': 'Industria', 'MMM': 'Industria', 'TXAR': 'Materiales', 'ALUA': 'Materiales', 'LOMA': 'Materiales', 'VALE': 'Materiales', 'GOLD': 'Materiales', 'NEM': 'Materiales',
}
CRYPTO_IDS = {'BTC': 'bitcoin', 'ETH': 'ethereum', 'SOL': 'solana', 'USDT': 'tether', 'USDC': 'usd-coin', 'DAI': 'dai', 'BNB': 'binancecoin',
              'XRP': 'ripple', 'ADA': 'cardano', 'DOGE': 'dogecoin', 'DOT': 'polkadot', 'AVAX': 'avalanche-2', 'LINK': 'chainlink',
              'LTC': 'litecoin', 'MATIC': 'matic-network', 'POL': 'polygon-ecosystem-token', 'TRX': 'tron', 'TON': 'the-open-network', 'SHIB': 'shiba-inu'}


def norm(t):
    return str(t or '').strip().upper()


def try_(name, fn, default=None):
    try:
        return fn()
    except Exception as e:  # una fuente caída no frena las demás
        log(f'  ! {name}: {e}')
        return default


def unit_fix(precio, ref):
    """Si el precio está ~10/100/1000 veces corrido respecto de lo que pagó el usuario, lo pasa a su misma unidad."""
    if not precio or not ref:
        return precio, None
    r = precio / ref
    if 0.02 < r < 50:
        return precio, None
    e = math.log10(r); k = round(e)
    if k != 0 and abs(e - k) < 0.15:
        return precio / (10 ** k), 10 ** k
    return None, 'descartado'


# ---------- 1) posiciones abiertas de todos los usuarios ----------
def posiciones():
    pos = {}
    for _, _, m in sb.user_coll('movs'):
        if m.get('tipo') not in ('inversion', 'venta') or m.get('clase') == 'Plazo fijo' or not m.get('ticker'):
            continue
        t = norm(m['ticker'])
        p = pos.setdefault(t, {'cant': 0.0, 'clase': m.get('clase'), 'refs': [], 'moneda': m.get('moneda') or 'ARS'})
        q = float(m.get('cantidad') or 0)
        if m['tipo'] == 'inversion':
            p['cant'] += q
            pu = float(m.get('precio') or 0) or (float(m.get('monto') or 0) / q if q else 0)
            if pu:
                p['refs'].append((m.get('moneda') or 'ARS', pu, float(m.get('tc') or 0)))
        else:
            p['cant'] -= q
    return {t: p for t, p in pos.items() if p['cant'] > 1e-9}


def ref_price(p, moneda, mep):
    vals = []
    for mon, pu, tc in p['refs']:
        if mon == moneda:
            vals.append(pu)
        elif mon == 'ARS' and moneda == 'USD':
            vals.append(pu / (tc or mep or 1))
        elif mon == 'USD' and moneda == 'ARS':
            vals.append(pu * (tc or mep or 1))
    return statistics.median(vals) if vals else None


# ---------- 2) fuentes ----------
def dolares():
    out = {}
    for d in sb.get_json('https://dolarapi.com/v1/dolares'):
        out[d.get('casa')] = d.get('venta')
    return {'mep': out.get('bolsa'), 'ccl': out.get('contadoconliqui'), 'oficial': out.get('oficial')}


def data912(panel):
    rows = sb.get_json(f'https://data912.com/live/{panel}') or []
    return {norm(r.get('symbol')): r for r in rows if r.get('c')}


def fci_all():
    out = []
    for cat in ('mercadoDinero', 'rentaFija', 'rentaMixta', 'rentaVariable', 'retornoTotal', 'otros'):
        for f in try_(f'fci {cat}', lambda: sb.get_json(f'https://api.argentinadatos.com/v1/finanzas/fci/{cat}/ultimo'), []) or []:
            if f.get('vcp'):
                out.append(f)
    return out


def toks(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'[^a-z0-9]+', ' ', s)
    stop = {'fondo', 'comun', 'de', 'inversion', 'fci', 'cuenta', 'la', 'el', 'y', 'clase'}
    return [w for w in s.split() if w not in stop]


def fci_match(ticker, fondos, alias):
    want = toks(alias.get(ticker, ticker))
    clase = re.search(r'clase\s*([a-z])\b', str(alias.get(ticker, ticker)).lower())
    best, score = None, 0.0
    for f in fondos:
        name = f"{f.get('fondo', '')} {f.get('tipo') or ''}"
        have = set(toks(name))
        if not want:
            continue
        sc = sum(1 for w in want if w in have) / len(want)
        if clase:
            fc = re.search(r'clase\s*([a-z])\b', name.lower())
            if fc and fc.group(1) != clase.group(1):
                sc -= 0.5
        if sc > score:
            best, score = f, sc
    return best if score >= 0.75 else None


def coingecko(ticks):
    ids = {t: CRYPTO_IDS[t] for t in ticks if t in CRYPTO_IDS}
    if not ids:
        return {}
    r = sb.get_json('https://api.coingecko.com/api/v3/simple/price?ids=' + ','.join(sorted(set(ids.values()))) + '&vs_currencies=usd')
    return {t: (r.get(i) or {}).get('usd') for t, i in ids.items() if (r.get(i) or {}).get('usd')}


def stooq_close(sym):
    txt = sb.get_text(f'https://stooq.com/q/l/?s={sym}&f=sd2t2ohlc&h&e=csv')
    lines = [l for l in txt.strip().splitlines() if l]
    if len(lines) < 2:
        return None
    cols = lines[1].split(',')
    try:
        return float(cols[6])
    except (ValueError, IndexError):
        return None


def tna_bna():
    for e in sb.get_json('https://api.argentinadatos.com/v1/finanzas/tasas/plazoFijo') or []:
        if 'NACION' in unicodedata.normalize('NFKD', str(e.get('entidad', ''))).encode('ascii', 'ignore').decode().upper():
            v = e.get('tnaClientes')
            if v:
                return round(v * 100, 2) if v < 1 else round(v, 2)
    return None


def ipc_serie():
    serie = {}
    for r in sb.get_json('https://api.argentinadatos.com/v1/finanzas/indices/inflacion') or []:
        f, v = str(r.get('fecha', ''))[:7], r.get('valor')
        if f and v is not None:
            serie[f] = round(float(v), 2)
    return serie


def velas(t, clase):
    kind = 'stocks' if clase == 'Acción' else 'cedears'
    rows = sb.get_json(f'https://data912.com/historical/{kind}/{t}') or []
    d = []
    for r in rows[-420:]:
        try:
            o, h, l, c = (float(r[k]) for k in ('o', 'h', 'l', 'c'))
        except (TypeError, ValueError, KeyError):
            continue
        if not (l <= c <= h and l <= o <= h):
            continue
        d.append([str(r.get('date'))[:10], o, h, l, c, float(r.get('v') or 0)])
    return d


# ---------- 3) armado ----------
def main():
    log(f'Precios {NOW_ISO}{" (prueba, no escribe)" if DRY else ""}')
    prev = try_('precios/actual', lambda: sb.market_get('precios/actual'), None) or {}
    prev_items = prev.get('items') or {}
    pos = posiciones()
    log(f'Posiciones abiertas: {len(pos)} -> {", ".join(sorted(pos))}')

    dol = try_('dolarapi', dolares, {}) or {}
    mep = dol.get('mep') or prev.get('mep')
    log(f'MEP {dol.get("mep")} · CCL {dol.get("ccl")} · oficial {dol.get("oficial")}')

    byma = {}
    for panel in ('arg_cedears', 'arg_stocks', 'arg_bonds', 'arg_corp', 'arg_notes'):
        byma[panel] = try_(f'data912 {panel}', lambda: data912(panel), {}) or {}
        log(f'data912 {panel}: {len(byma[panel])} símbolos')
    fondos = fci_all() if any(p['clase'] == 'FCI' for p in pos.values()) else []
    alias = {}
    ap = next((x for x in (os.path.join(ROOT, 'data', 'fci_alias.json'), os.path.join(os.path.dirname(__file__), 'fci_alias.json')) if os.path.exists(x)), None)
    if ap:
        alias = {norm(k): v for k, v in json.load(open(ap, encoding='utf-8')).items()}
    cripto = try_('coingecko', lambda: coingecko([t for t, p in pos.items() if p['clase'] == 'Cripto']), {}) or {}

    items, faltan, ajustes = {}, [], []
    for t, p in sorted(pos.items()):
        cl = p['clase']; precio = moneda = None; fecha = NOW_ISO; fuente = ''
        if cl in ('CEDEAR', 'Acción', 'Otro'):
            for panel in (['arg_cedears', 'arg_stocks'] if cl != 'Acción' else ['arg_stocks', 'arg_cedears']):
                r = byma[panel].get(t)
                if r:
                    precio, moneda, fuente = float(r['c']), 'ARS', 'data912'; break
        elif cl == 'Bono / ON':
            for panel in ('arg_bonds', 'arg_corp', 'arg_notes'):
                r = byma[panel].get(t + 'D') or byma[panel].get(t)
                if r:
                    precio = float(r['c']) / 100; moneda = 'USD' if byma[panel].get(t + 'D') else 'ARS'; fuente = 'data912'; break
        elif cl == 'Cripto':
            if cripto.get(t):
                precio, moneda, fuente = float(cripto[t]), 'USD', 'coingecko'
        elif cl == 'FCI':
            f = fci_match(t, fondos, alias)
            if f:
                precio, moneda, fuente = float(f['vcp']), 'ARS', f"argentinadatos ({f.get('fondo')})"
                fecha = str(f.get('fecha') or HOY)[:10]
                log(f'  FCI {t} -> {f.get("fondo")} {f.get("tipo") or ""} vcp {f["vcp"]} ({fecha})')
        if precio:
            ref = ref_price(p, moneda, mep)
            fixed, how = unit_fix(precio, ref)
            if how == 'descartado':
                log(f'  ! {t}: {precio} vs lo pagado {ref}: diferencia rara, no se guarda'); precio = None
            elif how:
                ajustes.append(f'{t} ÷{how}'); precio = fixed
        if precio:
            it = {'precio': round(precio, 6), 'moneda': moneda, 'clase': cl, 'fecha': fecha, 'fuente': fuente}
            sec = (prev_items.get(t) or {}).get('sector') or SECTORES.get(t)
            if sec and cl in ('CEDEAR', 'Acción'):
                it['sector'] = sec
            items[t] = it
        else:
            faltan.append(t)

    bench_hoy = {}
    spx = try_('stooq ^spx', lambda: stooq_close('%5Espx'))
    if spx: bench_hoy['spx'] = spx
    merv = try_('stooq ^merv', lambda: stooq_close('%5Emerv'))
    if merv: bench_hoy['merval'] = merv
    tna = try_('plazo fijo BNA', tna_bna)
    if tna: bench_hoy['tnaPF'] = tna
    for k, v in list(bench_hoy.items()):   # descarta valores absurdos contra el día anterior
        pv = (prev.get('bench') or {}).get(k)
        if pv and not (0.6 < v / pv < 1.6):
            log(f'  ! bench {k}={v} muy distinto del anterior ({pv}): se descarta'); bench_hoy.pop(k)
    log(f'Bench: {bench_hoy}')

    # actual = lo de hoy + lo anterior que hoy faltó (con su fecha original); el histórico solo lleva lo de hoy
    actual_items = {**{t: v for t, v in prev_items.items() if t in pos}, **items}
    bench_actual = {**(prev.get('bench') or {}), **bench_hoy, 'fecha': HOY}
    fuentes = 'data912 (BYMA), dolarapi (MEP/CCL/oficial), argentinadatos (FCI, PF, IPC), coingecko, stooq'
    actual = {'fecha': NOW_ISO, 'mep': mep, 'ccl': dol.get('ccl') or prev.get('ccl'), 'oficial': dol.get('oficial') or prev.get('oficial'),
              'bench': bench_actual, 'items': actual_items, 'fuente': fuentes}
    hist = {'fecha': HOY, 'mep': dol.get('mep'), 'ccl': dol.get('ccl'), 'oficial': dol.get('oficial'), 'bench': bench_hoy, 'items': items, 'fuente': fuentes}
    hist = {k: v for k, v in hist.items() if v not in (None, {}, '')}
    docs = {'precios/actual': actual}
    if NOW.weekday() < 5 and (items or dol.get('mep')):
        docs[f'precios/h-{HOY}'] = hist

    # inflación
    ser = try_('inflación', ipc_serie, {}) or {}
    if ser:
        old = try_('macro/ipc', lambda: sb.market_get('macro/ipc'), None) or {}
        merged = {**(old.get('serie') or {}), **ser}
        if merged != (old.get('serie') or {}):
            docs['macro/ipc'] = {**old, 'serie': merged, 'fuente': 'INDEC vía argentinadatos.com', 'actualizado': HOY}
            log(f'IPC: último mes {max(merged)} = {merged[max(merged)]}%')

    # velas diarias de lo que se tiene (y de lo que ya tenía velas)
    quiero = {t: p['clase'] for t, p in pos.items() if p['clase'] in ('CEDEAR', 'Acción')}
    for t, v in (try_('velas existentes', lambda: sb.market_coll('velas'), {}) or {}).items():
        if v.get('clase') in ('CEDEAR', 'Acción'):
            quiero.setdefault(t, v['clase'])
    for t, cl in sorted(quiero.items())[:60]:
        d = try_(f'velas {t}', lambda: velas(t, cl), [])
        if d and len(d) > 20:
            docs[f'velas/{t}'] = {'t': t, 'clase': cl, 'moneda': 'ARS', 'fuente': 'data912 (BYMA)', 'actualizado': HOY, 'd': d}
    log(f'Velas: {sum(1 for k in docs if k.startswith("velas/"))}')

    log(f'Actualizados {len(items)}/{len(pos)}. Faltan: {", ".join(faltan) or "ninguno"}. Unidades corregidas: {", ".join(ajustes) or "ninguna"}.')
    if DRY:
        print(json.dumps({k: v for k, v in docs.items() if not k.startswith('velas/')}, ensure_ascii=False, indent=1)[:6000])
        return
    sb.market_put(docs)
    log(f'Guardados {len(docs)} documentos.')


if __name__ == '__main__':
    main()

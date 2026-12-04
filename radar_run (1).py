#!/usr/bin/env python3
"""Recalcula el Radar de cada usuario (GitHub Actions).

Entrada común: data/radar_raw.json (datos de mercado, calidad y noticias del universo de 47 activos; lo sube
la tarea de Claude) + precios gratis de hoy (data912 y coingecko) para completar lo que falte.
Por usuario: sus movimientos, precios/actual (mercado), su radar/actual anterior y su radar/objetivo.
Escribe radar/actual y, si el RAW trae precios del día, radar/log-AAAA-MM-DD de cada usuario.
Uso: python3 scripts/radar_run.py [--dry]
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(__file__))
import sb  # noqa: E402
from radar_score import UNIVERSO  # noqa: E402

DRY = '--dry' in sys.argv
AR = datetime.timezone(datetime.timedelta(hours=-3))
NOW = datetime.datetime.now(AR)
HOY = NOW.date().isoformat()
HERE = os.path.dirname(os.path.abspath(__file__))
RAW_PATH = next((p for p in (os.path.join(HERE, '..', 'data', 'radar_raw.json'), os.path.join(HERE, 'radar_raw.json')) if os.path.exists(p)), os.path.join(HERE, 'radar_raw.json'))
log = lambda *a: print(*a, flush=True)  # noqa: E731
# distribución objetivo por perfil de inversor (% del total); "largo" = la de siempre
OBJ_PERFIL = {
    'conservador': {'clases': {'Liquidez': 40, 'ETF': 30, 'CEDEAR': 15, 'Acción': 10, 'Cripto': 5}, 'maxPosicion': 10, 'maxSector': 25},
    'moderado': {'clases': {'Liquidez': 20, 'ETF': 35, 'CEDEAR': 25, 'Acción': 15, 'Cripto': 5}, 'maxPosicion': 12, 'maxSector': 30},
    'largo': {'clases': {'Liquidez': 10, 'ETF': 40, 'CEDEAR': 30, 'Acción': 15, 'Cripto': 5}, 'maxPosicion': 15, 'maxSector': 30},
}


def precios_gratis():
    """Precio de hoy de los 47 del universo: BYMA (data912) en ARS y cripto en USD (coingecko)."""
    out = {}
    if NOW.weekday() < 5:
        paneles = {}
        for p in ('arg_cedears', 'arg_stocks', 'usa_stocks'):
            try:
                paneles[p] = {str(r.get('symbol', '')).upper(): r for r in sb.get_json(f'https://data912.com/live/{p}') or [] if r.get('c')}
            except Exception as e:
                log(f'  ! data912 {p}: {e}'); paneles[p] = {}
        for t, (_, clase, _) in UNIVERSO.items():
            if clase == 'Cripto':
                continue
            r = paneles['arg_stocks' if clase == 'Acción' else 'arg_cedears'].get(t)
            if r:
                it = {'precio': float(r['c']), 'moneda': 'ARS', 'fechaPrecio': HOY}
                u = paneles['usa_stocks'].get('BRK.B' if t == 'BRKB' else t)
                if clase == 'CEDEAR' and u:
                    it['precioUSD'] = float(u['c'])
                out[t] = it
    try:
        ids = {'BTC': 'bitcoin', 'ETH': 'ethereum', 'SOL': 'solana'}
        r = sb.get_json('https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana&vs_currencies=usd')
        for t, i in ids.items():
            if (r.get(i) or {}).get('usd'):
                out[t] = {'precio': float(r[i]['usd']), 'moneda': 'USD', 'fechaPrecio': HOY, 'fechaInferida': True}
    except Exception as e:
        log(f'  ! coingecko: {e}')
    return out


def main():
    raw = json.load(open(RAW_PATH, encoding='utf-8')) if os.path.exists(RAW_PATH) else {'items': {}}
    solo_noticias = bool(raw.get('soloNoticias'))
    gratis = precios_gratis() if not solo_noticias else {}
    items = {t: dict(v) for t, v in (raw.get('items') or {}).items()}
    usados = 0
    for t, g in gratis.items():
        it = items.setdefault(t, {})
        # si el RAW no trae precio de hoy, usamos el gratuito (más nuevo)
        if not it.get('precio') or str(it.get('fechaPrecio') or '') < HOY:
            for k in ('precio', 'moneda', 'fechaPrecio', 'precioUSD', 'fechaInferida'):
                if k in g:
                    it[k] = g[k]
            usados += 1
    raw = {**raw, 'items': items}
    if not solo_noticias:
        raw['fecha'] = NOW.isoformat(timespec='seconds')
        raw['fuente'] = (raw.get('fuente') or 'radar') + ' + data912/coingecko ' + HOY
    log(f'RAW: {len(items)} items ({usados} con precio gratuito de hoy){" · solo noticias" if solo_noticias else ""}')

    precios = sb.market_get('precios/actual') or {}
    owners = sorted({o for o, _, _ in sb.user_coll('movs')})
    log(f'Usuarios con movimientos: {len(owners)}')
    for owner in owners:
        with tempfile.TemporaryDirectory() as d:
            md = os.path.join(d, 'movs'); os.makedirs(md)
            for _, i, m in sb.user_coll('movs', owner):
                json.dump(m, open(os.path.join(md, f'{i}.json'), 'w', encoding='utf-8'), ensure_ascii=False)
            prev = sb.user_get(owner, 'radar/actual') or {}
            obj = sb.user_get(owner, 'radar/objetivo')
            if not obj:   # sin objetivo propio: el del perfil de inversor que eligió al registrarse
                pi = (sb.user_get(owner, 'perfil/main') or {}).get('perfilInversor')
                obj = OBJ_PERFIL.get(pi)
            r = dict(raw)
            if solo_noticias and prev.get('fecha'):
                r['fecha'] = prev['fecha']   # no altera la antigüedad de los precios ni el historial
            paths = {}
            for k, v in (('raw', r), ('precios', precios), ('prev', prev), ('obj', obj)):
                if v is not None:
                    paths[k] = os.path.join(d, k + '.json'); json.dump(v, open(paths[k], 'w', encoding='utf-8'), ensure_ascii=False)
            args = [sys.executable, os.path.join(HERE, 'radar_score.py'), paths['raw'], md, paths['precios'], paths['prev']]
            if 'obj' in paths:
                args.append(paths['obj'])
            res = subprocess.run(args, capture_output=True, text=True)
            if res.returncode != 0:
                log(f'  ! {owner[:8]}: radar_score falló: {res.stderr[-800:]}'); continue
            out = json.loads(res.stdout)
            docs = {'radar/actual': out}
            if not solo_noticias:
                docs[f'radar/log-{HOY}'] = out['log']
            log(f'  {owner[:8]}: top {", ".join(out.get("ranking", [])[:5])} · vigilar {len(out.get("vigilar", []))}')
            if not DRY:
                sb.user_put(owner, docs)


if __name__ == '__main__':
    main()

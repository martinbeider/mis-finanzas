#!/usr/bin/env python3
"""Radar de inversiones – Mis Finanzas (Martin). Puntaje de largo plazo.

Uso:
  python3 radar_score.py RAW.json MOVS_DIR PRECIOS_ACTUAL.json [RADAR_PREV.json] [OBJETIVO.json] > radar_actual.json

OBJETIVO.json (opcional; documento `radar/objetivo` de la base, editable desde la app):
  {"clases": {"Liquidez": %, "ETF": %, "CEDEAR": %, "Acción": %, "Cripto": %},  # % del total invertido, suman 100
   "maxPosicion": %,   # tope de un solo activo dentro de acciones/CEDEARs/ETF/cripto
   "maxSector": %}     # tope de un sector dentro de acciones/CEDEARs/ETF/cripto
  Si falta, se usa el del radar anterior y si no, OBJ_DEF.

RAW.json = datos de mercado y noticias juntados hoy:
  {"fecha": ISO, "fuente": str, "items": {TICKER: {
     "precio": n,            # CEDEAR/Accion en ARS; Cripto en USD
     "moneda": "ARS"|"USD",
     "fechaPrecio": "YYYY-MM-DD",
     "precioUSD": n|null,    # precio del subyacente en USD (CEDEAR)
     "ratio": n|null,        # ratio CEDEAR
     "high52": n|null, "low52": n|null,   # en USD (CEDEAR/Cripto) – lento, puede tener semanas
     "pe": n|null, "fpe": n|null,         # P/E y P/E futuro – lento
     "perf1m": pct|null, "perf1y": pct|null,  # en % (ej. -12.5). CEDEAR: variación 52 semanas del subyacente en USD
     "max52ARS": n|null,     # Acción: cierre máximo de 52 semanas en ARS (rava)
     "roe": %, "roic": %, "margen": %, "deudaPat": n, "crecVentas": %,  # calidad – lento (stockanalysis statistics)
     "tono": -2..2, "resumen": str, "riesgo": str, "proxResultados": "YYYY-MM-DD"|null,
     "noticias": [{"titulo","url","fuente","fecha","tono"}],
     "fechaNoticias": "YYYY-MM-DD", "dudoso": bool,
     "fechaInferida": bool   # la fuente no muestra fecha del precio (se usó la de la consulta) }}}
Los campos que falten se completan con los del radar anterior (RADAR_PREV) si existen.
"""
import json, os, sys, glob, statistics, datetime, math

UNIVERSO = {
 # ticker: (nombre, clase, sector)
 'SPY': ('S&P 500 (ETF)', 'CEDEAR', 'ETF / índice'), 'QQQ': ('Nasdaq 100 (ETF)', 'CEDEAR', 'ETF / índice'),
 'GLD': ('Oro (ETF)', 'CEDEAR', 'ETF / índice'),
 'AAPL': ('Apple', 'CEDEAR', 'Tecnología'), 'MSFT': ('Microsoft', 'CEDEAR', 'Tecnología'), 'NVDA': ('Nvidia', 'CEDEAR', 'Tecnología'),
 'AVGO': ('Broadcom', 'CEDEAR', 'Tecnología'), 'TSM': ('TSMC', 'CEDEAR', 'Tecnología'), 'ASML': ('ASML', 'CEDEAR', 'Tecnología'),
 'GOOGL': ('Alphabet (Google)', 'CEDEAR', 'Comunicaciones'), 'META': ('Meta', 'CEDEAR', 'Comunicaciones'),
 'AMZN': ('Amazon', 'CEDEAR', 'Consumo discrecional'), 'TSLA': ('Tesla', 'CEDEAR', 'Consumo discrecional'),
 'MELI': ('MercadoLibre', 'CEDEAR', 'Consumo discrecional'), 'MCD': ("McDonald's", 'CEDEAR', 'Consumo discrecional'),
 'BABA': ('Alibaba', 'CEDEAR', 'Consumo discrecional'),
 'KO': ('Coca-Cola', 'CEDEAR', 'Consumo básico'), 'PEP': ('PepsiCo', 'CEDEAR', 'Consumo básico'), 'PG': ('Procter & Gamble', 'CEDEAR', 'Consumo básico'),
 'WMT': ('Walmart', 'CEDEAR', 'Consumo básico'), 'COST': ('Costco', 'CEDEAR', 'Consumo básico'),
 'JNJ': ('Johnson & Johnson', 'CEDEAR', 'Salud'), 'LLY': ('Eli Lilly', 'CEDEAR', 'Salud'), 'UNH': ('UnitedHealth', 'CEDEAR', 'Salud'),
 'ABBV': ('AbbVie', 'CEDEAR', 'Salud'),
 'JPM': ('JPMorgan', 'CEDEAR', 'Financiero'), 'BRKB': ('Berkshire Hathaway', 'CEDEAR', 'Financiero'), 'V': ('Visa', 'CEDEAR', 'Financiero'),
 'MA': ('Mastercard', 'CEDEAR', 'Financiero'), 'NU': ('Nubank', 'CEDEAR', 'Financiero'),
 'XOM': ('ExxonMobil', 'CEDEAR', 'Energía'), 'CVX': ('Chevron', 'CEDEAR', 'Energía'), 'VIST': ('Vista Energy', 'CEDEAR', 'Energía'),
 'CAT': ('Caterpillar', 'CEDEAR', 'Industria'),
 'GGAL': ('Grupo Galicia', 'Acción', 'Financiero'), 'BMA': ('Banco Macro', 'Acción', 'Financiero'),
 'YPFD': ('YPF', 'Acción', 'Energía'), 'TGSU2': ('TGS', 'Acción', 'Energía'),
 'PAMP': ('Pampa Energía', 'Acción', 'Servicios públicos'), 'CEPU': ('Central Puerto', 'Acción', 'Servicios públicos'),
 'TXAR': ('Ternium Argentina', 'Acción', 'Materiales'), 'ALUA': ('Aluar', 'Acción', 'Materiales'), 'LOMA': ('Loma Negra', 'Acción', 'Materiales'),
 'CRES': ('Cresud', 'Acción', 'Consumo básico'),
 'BTC': ('Bitcoin', 'Cripto', 'Cripto'), 'ETH': ('Ethereum', 'Cripto', 'Cripto'), 'SOL': ('Solana', 'Cripto', 'Cripto'),
}
BROAD = {'SPY', 'QQQ'}
PESOS = {'encaje': 0.35, 'precio': 0.5, 'noticias': 0.15}
SLOW = ['high52', 'low52', 'pe', 'fpe', 'precioUSD', 'ratio', 'perf1y', 'perf1m', 'max52ARS', 'roe', 'roic', 'margen',
        'deudaPat', 'crecVentas', 'tono', 'resumen', 'riesgo', 'proxResultados', 'noticias', 'fechaNoticias']
# distribución objetivo por defecto (perfil largo plazo, no necesita la plata); Martin la cambia desde la app
OBJ_DEF = {'clases': {'Liquidez': 10, 'ETF': 40, 'CEDEAR': 30, 'Acción': 15, 'Cripto': 5}, 'maxPosicion': 15, 'maxSector': 30}
CLASE_C = {'Liquidez': 'liquidez', 'ETF': 'ETFs', 'CEDEAR': 'CEDEARs de empresas', 'Acción': 'acciones argentinas', 'Cripto': 'cripto'}
CLASE_L = {'Liquidez': 'Liquidez y renta fija (FCI, plazo fijo, bonos)', 'ETF': 'ETFs (índices y oro)',
           'CEDEAR': 'CEDEARs de empresas', 'Acción': 'Acciones argentinas', 'Cripto': 'Cripto'}
# precio/valuación: pesos de cada factor (se renormalizan con los que haya)
F_PESOS = {'val': 0.25, 'cal': 0.25, 'desc': 0.15, 'mom': 0.15, 'prima': 0.20}


def clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, x))


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def load_movs(path):
    if os.path.isdir(path):
        return [load(f) for f in glob.glob(os.path.join(path, '**', '*.json'), recursive=True)]
    d = load(path)
    return d if isinstance(d, list) else list(d.values())


def norm(t):
    return str(t or '').strip().upper().replace('.', '')


def bucket(t, clase, sector):
    if clase in ('FCI', 'Plazo fijo', 'Bono / ON'):
        return 'Liquidez'
    if clase == 'Cripto':
        return 'Cripto'
    if clase == 'Acción':
        return 'Acción'
    if sector == 'ETF / índice':
        return 'ETF'
    return 'CEDEAR'


def edad(hoy, f):
    try:
        return (datetime.date.fromisoformat(hoy[:10]) - datetime.date.fromisoformat(str(f)[:10])).days
    except (TypeError, ValueError):
        return None


def factor_noticias(r, hoy):
    """1 si las noticias son de los últimos 3 días; baja hasta 0.3 a los 21 días; 0.5 si hay tono sin noticias."""
    fechas = [n.get('fecha') for n in (r.get('noticias') or []) if n.get('fecha')]
    edades = [e for e in (edad(hoy, f) for f in fechas) if e is not None]
    if not edades:
        return 0.5 if r.get('tono') else 0.0
    e = max(0, min(edades))
    if e <= 3:
        return 1.0
    return round(max(0.3, 1 - (e - 3) * 0.7 / 18), 2)


def cartera(movs, precios):
    """Posiciones abiertas valuadas en ARS. Devuelve dict ticker -> {cant, clase, valor, sector}."""
    pos = {}
    for m in movs:
        if m.get('tipo') not in ('inversion', 'venta') or m.get('clase') == 'Plazo fijo':
            continue
        t = norm(m.get('ticker'))
        p = pos.setdefault(t, {'cant': 0.0, 'costo': 0.0, 'clase': m.get('clase')})
        q = float(m.get('cantidad') or 0)
        amt = float(m.get('monto') or 0)
        tc = float(m.get('tc') or 0) or float(precios.get('mep') or 1)
        amt_ars = amt if (m.get('moneda') or 'ARS') == 'ARS' else amt * tc
        if m['tipo'] == 'inversion':
            p['cant'] += q; p['costo'] += amt_ars
        else:
            f = min(1.0, q / p['cant']) if p['cant'] else 1.0
            p['cant'] -= q; p['costo'] -= p['costo'] * f
    mep = float(precios.get('mep') or 0)
    items = precios.get('items') or {}
    out = {}
    for t, p in pos.items():
        if p['cant'] <= 1e-9:
            continue
        pr = items.get(t) or items.get(t.replace('BRKB', 'BRK.B')) or {}
        precio = float(pr.get('precio') or 0)
        valor = p['cant'] * precio * (mep if pr.get('moneda') == 'USD' else 1) if precio else p['costo']
        # control de unidades igual que la app: si la diferencia con el costo es ~10/100/1000x (VCP cada 1000
        # cuotapartes, bonos cada 100 VN) se corrige sola dividiendo por esa potencia de 10; si no, al costo
        if precio and p['costo'] > 0 and (valor / p['costo'] > 50 or valor / p['costo'] < 0.02):
            e = math.log10(valor / p['costo']); k = round(e)
            valor = valor / (10 ** k) if (k != 0 and abs(e - k) < 0.15) else p['costo']
        sector = pr.get('sector') or (UNIVERSO.get(t, (None, None, None))[2])
        if p['clase'] == 'FCI': sector = 'Fondos (FCI)'
        elif p['clase'] == 'Cripto': sector = 'Cripto'
        elif p['clase'] == 'Bono / ON': sector = 'Renta fija'
        out[t] = {'cant': p['cant'], 'clase': p['clase'], 'valor': valor, 'sector': sector or 'Otro'}
    return out


def main():
    raw = load(sys.argv[1])
    movs = load_movs(sys.argv[2])
    precios = load(sys.argv[3])
    prev = load(sys.argv[4]) if len(sys.argv) > 4 and os.path.exists(sys.argv[4]) else {}
    prev_items = prev.get('items') or {}
    hoy = (raw.get('fecha') or datetime.datetime.now().isoformat())[:10]
    obj = json.loads(json.dumps(OBJ_DEF))
    src_obj = load(sys.argv[5]) if len(sys.argv) > 5 and os.path.exists(sys.argv[5]) else (prev.get('objetivo') or {})
    if isinstance(src_obj.get('clases'), dict):
        cl = {k: float(src_obj['clases'].get(k) or 0) for k in OBJ_DEF['clases']}
        tot_cl = sum(cl.values())
        if tot_cl > 0:
            obj['clases'] = {k: round(v * 100 / tot_cl, 1) for k, v in cl.items()}
    for k in ('maxPosicion', 'maxSector'):
        if src_obj.get(k):
            obj[k] = float(src_obj[k])

    # ---- cartera actual ----
    pos = cartera(movs, precios)
    total = sum(p['valor'] for p in pos.values()) or 1.0
    riesgo_tot = sum(p['valor'] for p in pos.values() if p['clase'] in ('CEDEAR', 'Acción', 'Cripto', 'Otro')) or 1.0
    sect = {}
    for p in pos.values():
        if p['clase'] in ('CEDEAR', 'Acción', 'Cripto', 'Otro'):
            sect[p['sector']] = sect.get(p['sector'], 0) + p['valor']
    w_sect = {k: v / riesgo_tot for k, v in sect.items()}
    w_ar = sum(p['valor'] for p in pos.values() if p['clase'] == 'Acción') / riesgo_tot
    w_cripto = sum(p['valor'] for p in pos.values() if p['clase'] == 'Cripto') / riesgo_tot
    w_fci = sum(p['valor'] for p in pos.values() if p['clase'] == 'FCI') / total
    # distribución actual por grupo (sobre el total, FCI incluido)
    act_b = {k: 0.0 for k in OBJ_DEF['clases']}
    for t, p in pos.items():
        act_b[bucket(t, p['clase'], p['sector'])] += p['valor']
    act_pct = {k: v / total * 100 for k, v in act_b.items()}
    gap = {k: obj['clases'][k] - act_pct[k] for k in act_b}

    # ---- mezclar datos de hoy con los anteriores ----
    items = {}
    for t, (nombre, clase, sector) in UNIVERSO.items():
        r = dict((raw.get('items') or {}).get(t) or {})
        pv = prev_items.get(t) or {}
        if not r.get('precio') and pv.get('precio'):
            r['precio'] = pv['precio']; r['fechaPrecio'] = pv.get('fechaPrecio'); r['precioViejo'] = True
        for k in SLOW:
            if r.get(k) in (None, '', []) and pv.get(k) not in (None, '', []):
                r[k] = pv[k]
        r.update({'nombre': nombre, 'clase': clase, 'sector': sector})
        r.setdefault('moneda', 'USD' if clase == 'Cripto' else 'ARS')
        items[t] = r

    # CCL implícito y prima de cada CEDEAR contra la mediana del universo (mismo momento de datos)
    ccls = []
    for t, r in items.items():
        if r['clase'] == 'CEDEAR' and r.get('precio') and r.get('precioUSD') and r.get('ratio'):
            r['cclImpl'] = round(r['precio'] * r['ratio'] / r['precioUSD'], 2)
            ccls.append(r['cclImpl'])
    ccl_ref = statistics.median(ccls) if len(ccls) >= 5 else float(precios.get('ccl') or 0) or None
    for r in items.values():
        if r.get('cclImpl') and ccl_ref:
            r['prima'] = round((r['cclImpl'] / ccl_ref - 1) * 100, 2)
            if abs(r['prima']) > 8:  # ratio o precio desfasado: no confiable
                r['prima'] = None; r['dudoso'] = True

    # ---- puntajes ----
    for t, r in items.items():
        sc, motivos, alertas = {}, [], []
        parts = []
        if r.get('fpe') and r['fpe'] > 0:
            # las acciones argentinas cotizan con descuento por riesgo país: se ajusta el P/E para no premiarlas de más
            f_adj = r['fpe'] * (1.6 if r['clase'] == 'Acción' else 1.0)
            sc['val'] = clamp(100 - (f_adj - 10) * 2.5); parts.append('val')
        # calidad: rentabilidad, márgenes, deuda y crecimiento esperado (lo que hace que una empresa valga más con los años)
        cal = []
        rent = r.get('roe') if r['sector'] == 'Financiero' else (r.get('roic') if r.get('roic') is not None else r.get('roe'))
        if rent is not None: cal.append(clamp(rent * 4))
        if r.get('margen') is not None: cal.append(clamp(r['margen'] * 4))
        if r.get('deudaPat') is not None and r['sector'] != 'Financiero': cal.append(clamp(100 - r['deudaPat'] * 40))
        if r.get('crecVentas') is not None: cal.append(clamp(50 + r['crecVentas'] * 3))
        if len(cal) >= 2:
            sc['cal'] = round(sum(cal) / len(cal), 1); parts.append('cal')
        if r['clase'] == 'CEDEAR':
            px, hi = r.get('precioUSD'), r.get('high52')
        elif r['clase'] == 'Cripto':
            px, hi = r.get('precio'), r.get('high52')
        else:
            px, hi = r.get('precio'), r.get('max52ARS')
        if px and hi:
            r['dist'] = round((px / hi - 1) * 100, 1)
            d = -r['dist']
            # descuento: suma hasta -35%; más abajo deja de sumar (puede ser un problema, no una oferta)
            sc['desc'] = clamp(d / 35 * 100) if d <= 35 else clamp(100 - (d - 35) * 1.5, 40)
            if (r.get('perf1y') or 0) < -30 and (r.get('tono') or 0) < 0:
                sc['desc'] = min(sc['desc'], 50)
            parts.append('desc')
        if r.get('perf1y') is not None:
            sc['mom'] = clamp(50 + r['perf1y']); parts.append('mom')
        if r.get('prima') is not None:
            sc['prima'] = clamp(50 - r['prima'] * 10); parts.append('prima')
        wsum = sum(F_PESOS[k] for k in parts)
        sc['precio'] = round(sum(sc[k] * F_PESOS[k] for k in parts) / wsum, 1) if wsum else None
        r['conf'] = 'alta' if len(parts) >= 3 else 'media' if len(parts) == 2 else 'baja'
        if r['clase'] == 'Cripto' and parts:
            r['conf'] = 'media'
        if r.get('fechaInferida') and r['conf'] == 'alta':
            r['conf'] = 'media'
        fp = r.get('fechaPrecio')
        viejo = (not fp) or (edad(hoy, fp) or 0) > 6
        if r.get('dudoso') or viejo:
            r['conf'] = 'baja'

        fn = factor_noticias(r, hoy)
        r['pesoNoticias'] = fn
        sc['noticias'] = round(clamp(50 + (r.get('tono') or 0) * 20 * fn), 1)

        # encaje = 60% lo que le falta a tu distribución objetivo + 40% diversificación por sector y por activo
        b = bucket(t, r['clase'], r['sector'])
        ws = w_sect.get(r['sector'], 0.0)
        tengo = t in pos or (t == 'BRKB' and 'BRK.B' in pos)
        peso = (pos.get(t) or {}).get('valor', 0) / riesgo_tot if tengo else 0.0
        enc_cl = clamp(50 + gap[b] * 2.5)
        enc_sec = 100 - ws * 200
        if ws * 100 > obj['maxSector']: enc_sec -= (ws * 100 - obj['maxSector']) * 2
        if tengo: enc_sec -= peso * 100 + max(0, peso * 100 - obj['maxPosicion']) * 3
        if t in BROAD: enc_sec += 10
        enc = 0.6 * enc_cl + 0.4 * clamp(enc_sec)
        sc['encajeClase'] = round(enc_cl, 1)
        sc['encaje'] = round(clamp(enc), 1)

        if sc['precio'] is None:
            sc['total'] = None
        else:
            sc['total'] = round(PESOS['encaje'] * sc['encaje'] + PESOS['precio'] * sc['precio'] + PESOS['noticias'] * sc['noticias'], 1)

        # motivos legibles
        if gap[b] >= 5: motivos.append(f"Te faltan {CLASE_C[b]}: tenés {act_pct[b]:.0f}% y tu objetivo es {obj['clases'][b]:.0f}%.")
        elif gap[b] <= -5: alertas.append(f"Ya tenés de más en {CLASE_C[b]}: {act_pct[b]:.0f}% contra un objetivo de {obj['clases'][b]:.0f}%.")
        if ws == 0: motivos.append(f"Diversifica: no tenés nada en {r['sector']}.")
        elif ws < 0.12: motivos.append(f"{r['sector']} pesa poco en tu cartera ({ws*100:.0f}%).")
        elif ws * 100 > obj['maxSector']: alertas.append(f"{r['sector']} ya es el {ws*100:.0f}% de tus acciones/CEDEARs (tu tope: {obj['maxSector']:.0f}%).")
        if tengo: alertas.append(f"Ya la tenés ({peso*100:.0f}% de tus acciones/CEDEARs/cripto" + (f"; tu tope por activo es {obj['maxPosicion']:.0f}%)." if peso * 100 > obj['maxPosicion'] else ")."))
        if t in BROAD: motivos.append('Un ETF ya diversifica en cientos de empresas.')
        if 'val' in sc:
            if r['fpe'] <= 15: motivos.append(f"Barata por ganancias esperadas (P/E futuro {r['fpe']:.1f}).")
            elif r['fpe'] >= 35: alertas.append(f"Cara por ganancias esperadas (P/E futuro {r['fpe']:.0f}).")
        if 'cal' in sc:
            if sc['cal'] >= 70: motivos.append(f"Empresa de buena calidad: rentable, con márgenes altos y deuda manejable ({sc['cal']:.0f}/100).")
            elif sc['cal'] < 40: alertas.append(f"Calidad floja: poca rentabilidad, márgenes bajos o mucha deuda ({sc['cal']:.0f}/100).")
        if r.get('dist') is not None:
            if r['dist'] <= -50: alertas.append(f"Cayó {abs(r['dist']):.0f}% desde su máximo: puede ser oportunidad o un problema de fondo.")
            elif r['dist'] <= -20: motivos.append(f"Está {abs(r['dist']):.0f}% abajo de su máximo{' histórico' if r['clase']=='Cripto' else ' de 52 semanas'}{' (en pesos)' if r['clase']=='Acción' else ''}.")
            elif r['dist'] > -5: alertas.append('Está cerca de su máximo: comprás caro respecto del último año.')
        if r.get('prima') is not None:
            if r['prima'] <= -1: motivos.append(f"El CEDEAR está {abs(r['prima']):.1f}% más barato que el CCL promedio.")
            elif r['prima'] >= 1.5: alertas.append(f"El CEDEAR está {r['prima']:.1f}% más caro que el CCL promedio: conviene esperar.")
        if (r.get('tono') or 0) >= 1 and r.get('resumen') and fn >= 0.5: motivos.append(r['resumen'])
        if (r.get('tono') or 0) <= -1 and r.get('resumen') and fn >= 0.5: alertas.append(r['resumen'])
        pr = r.get('proxResultados')
        if pr and hoy <= pr:
            dd = (datetime.date.fromisoformat(pr) - datetime.date.fromisoformat(hoy)).days
            if dd <= 14: alertas.append(f"Presenta resultados el {pr[8:10]}/{pr[5:7]}: suele moverse mucho ese día.")
        if r['conf'] == 'baja': alertas.append('Datos incompletos o sin confirmar: no entra al ranking.')
        r['sc'] = sc; r['motivos'] = motivos[:4]; r['alertas'] = alertas[:4]; r['tengo'] = tengo; r['peso'] = round(peso * 100, 1); r['grupo'] = b

    # ---- historial propio (1 punto por semana, 60 semanas) ----
    hist = prev.get('hist') or {}
    for t, r in items.items():
        if not r.get('precio') or r.get('precioViejo') or r.get('dudoso'):
            continue
        v = r.get('precioUSD') or r['precio']
        h = hist.setdefault(t, [])
        if h and h[-1][0][:8] == hoy[:8] and (datetime.date.fromisoformat(hoy) - datetime.date.fromisoformat(h[-1][0])).days < 7:
            h[-1] = [hoy, v]
        else:
            h.append([hoy, v])
        hist[t] = h[-60:]
    # perf1y propio cuando haya 1 año de historia
    for t, r in items.items():
        h = hist.get(t) or []
        if r.get('perf1y') is None and len(h) >= 50:
            r['perf1yPropio'] = round((h[-1][1] / h[0][1] - 1) * 100, 1)

    cand = sorted([t for t, r in items.items() if r['sc']['total'] is not None and r['conf'] != 'baja'],
                  key=lambda t: -items[t]['sc']['total'])
    # ranking diversificado: máx. 2 por sector, 3 acciones argentinas y 1 cripto
    rank, n_sec, n_cl = [], {}, {}
    lim_cl = {'Acción': 3, 'Cripto': 1}
    for t in cand:
        r = items[t]
        if n_sec.get(r['sector'], 0) >= 2 or n_cl.get(r['clase'], 0) >= lim_cl.get(r['clase'], 99):
            continue
        rank.append(t); n_sec[r['sector']] = n_sec.get(r['sector'], 0) + 1; n_cl[r['clase']] = n_cl.get(r['clase'], 0) + 1
    vigilar = []
    for t, p in pos.items():
        r = items.get(t)
        w = p['valor'] / riesgo_tot if p['clase'] != 'FCI' else 0
        motivo = []
        if w * 100 > obj['maxPosicion']: motivo.append(f"pesa {w*100:.0f}% de tus acciones/CEDEARs/cripto (tu tope: {obj['maxPosicion']:.0f}%)")
        if r and (r.get('tono') or 0) <= -1 and (r.get('pesoNoticias') or 0) >= 0.5: motivo.append('noticias negativas: ' + (r.get('riesgo') or r.get('resumen') or ''))
        if r and r['sc'].get('total') is not None and r['sc']['total'] < 45: motivo.append('puntaje bajo en el radar')
        if r and r.get('proxResultados') and hoy <= r['proxResultados'] <= (datetime.date.fromisoformat(hoy) + datetime.timedelta(days=14)).isoformat():
            motivo.append(f"presenta resultados el {r['proxResultados'][8:10]}/{r['proxResultados'][5:7]}")
        if motivo:
            vigilar.append({'t': t, 'motivo': '; '.join(motivo)})

    # ---- plan: distancia a la distribución objetivo ----
    plan = {'clases': [], 'totalARS': round(total)}
    for k in OBJ_DEF['clases']:
        plan['clases'].append({'k': k, 'label': CLASE_L[k], 'actual': round(act_pct[k], 1), 'objetivo': obj['clases'][k],
                               'actualARS': round(act_b[k]), 'difARS': round(gap[k] / 100 * total)})
    exc = -gap['Liquidez'] / 100 * total
    if exc > 0.05 * total:
        faltan = sorted([c for c in plan['clases'] if c['k'] != 'Liquidez' and c['difARS'] > 0], key=lambda c: -c['difARS'])
        mon = lambda v: f"${v/1e6:.1f} M".replace('.', ',') if v >= 1e6 else f"${v/1e3:.0f} mil"
        reparto = ', '.join(f"{CLASE_C[c['k']]} {mon(c['difARS'])}" for c in faltan[:3])
        vigilar.append({'t': 'Liquidez', 'motivo': f"tenés {act_pct['Liquidez']:.0f}% en FCI/liquidez y tu objetivo es {obj['clases']['Liquidez']:.0f}%: "
                        f"hay ~{mon(exc)} que podrías invertir de a poco" + (f" (lo que más falta: {reparto})" if reparto else '') + '.'})
        plan['excedenteLiquidezARS'] = round(exc)
    ccl_conv = ccl_ref or float(precios.get('ccl') or 0) or None

    def usd(r):
        if not r or not r.get('precio'):
            return None
        if r.get('moneda') == 'USD':
            return r['precio']
        return round(r['precio'] / ccl_conv, 4) if ccl_conv else None
    log = {'fecha': hoy, 'spy': (items.get('SPY') or {}).get('precio'), 'spyUSD': usd(items.get('SPY')), 'ccl': round(ccl_conv, 2) if ccl_conv else None,
           'top': [{'t': t, 'precio': items[t]['precio'], 'moneda': items[t]['moneda'], 'precioUSD': usd(items[t]), 'total': items[t]['sc']['total']} for t in rank[:10]]}

    out = {
        'fecha': raw.get('fecha'), 'objetivo': obj, 'plan': plan, 'log': log, 'fuente': raw.get('fuente'), 'perfil': 'Largo plazo', 'pesos': PESOS,
        'cclRef': round(ccl_ref, 2) if ccl_ref else None,
        'cartera': {'totalARS': round(total), 'riesgoARS': round(riesgo_tot), 'sectores': {k: round(v * 100, 1) for k, v in w_sect.items()},
                    'pesoAcciones': round(w_ar * 100, 1), 'pesoCripto': round(w_cripto * 100, 1), 'pesoFCI': round(w_fci * 100, 1),
                    'grupos': {k: round(v, 1) for k, v in act_pct.items()}},
        'items': items, 'ranking': rank[:10], 'vigilar': vigilar, 'hist': hist, 'version': 2,
    }
    json.dump(out, sys.stdout, ensure_ascii=False, separators=(',', ':'))


if __name__ == '__main__':
    main()

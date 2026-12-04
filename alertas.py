#!/usr/bin/env python3
"""Alarmas – Mis Finanzas. Evalúa las alarmas guardadas en la app contra el radar del día.

Uso:
  python3 alertas.py RADAR_ACTUAL.json ALERTAS_DIR HOY_ISO [NOMBRE] > resultado.json

ALERTAS_DIR = carpeta con un JSON por alarma (colección `alertas`; el nombre del archivo, sin .json, es el id).
Cada alarma:
  {"alcance": "uno"|"lista"|"cartera"|"top10"|"todos" (si falta: "uno"),
   "t": TICKER (alcance "uno"), "ts": [TICKER, ...] (alcance "lista"),
   "tipo": str, "op": str, "valor": n, "frec": "una"|"cruce", "activa": bool,
   "refs": {TICKER: precio al crearla} (solo tipo "cambio"; "ref" suelto en alarmas viejas de un activo),
   "nota": str, "estado": {"por": {TICKER: {...}}, "ultimaVez", "veces", "ultimoTexto"}}
Miembros: "cartera" = items del radar con tengo = true; "top10" = ranking del día; "todos" = todos los items del radar.
Tipos (los datos salen de radar_actual.items[TICKER]):
  precio     op "mayor"|"menor"  valor en la moneda del activo (ARS CEDEAR/Acción, USD cripto)
  cambio     op "sube"|"baja"    valor = % desde el precio de referencia `ref`
  pe, fpe    op "mayor"|"menor"  P/E actual o futuro
  dist       valor = % abajo del máximo de 52 semanas (cripto: máximo histórico) -> se cumple si dist <= -valor
  puntaje    op "mayor"|"menor"  puntaje total del radar (0-100)
  top10      entra al top 10 del radar
  noticias   op "neg"|"pos"      tono de las noticias del día (<= -1 / >= 1); avisa una vez por cada tanda de noticias
  resultados valor = días        presenta resultados en <= valor días (fecha confirmada); avisa una vez por fecha
Frecuencia (tipos de umbral): "una" = avisa una vez por activo (si es de un solo activo, después se desactiva);
"cruce" = avisa cada vez que pasa de no cumplirse a cumplirse. En "cambio", un activo que entra a un grupo después
toma como referencia el precio del primer día que se revisa (ese día no avisa).
Precio y variación no se evalúan con datos marcados como dudosos.

Salida: {"disparadas": [{"id","t","texto","valorActual"}], "updates": {id: {campos a mezclar (update)}},
         "asunto": str|null, "html": str|null, "texto": str|null}
"""
import json, os, sys, glob, datetime, html as H

APP = os.environ.get('MF_APP_URL', '').rstrip('/') or 'https://claude.ai/artifact/7X5yZkdkAQf23yQW17yPjR'
UMBRAL = {'precio', 'cambio', 'pe', 'fpe', 'dist', 'puntaje', 'top10'}


def num(v):
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def fnum(v, d=None):
    if v is None:
        return '—'
    if d is None:
        d = 2 if abs(v) < 100 else 0
    s = f"{abs(v):,.{d}f}".replace(',', 'X').replace('.', ',').replace('X', '.')
    return ('−' if v < 0 else '') + s


def fpx(v, mon):
    return ('US$ ' if mon == 'USD' else '$ ') + fnum(v)


def fdate(d):
    return f"{d[8:10]}/{d[5:7]}" if d and len(d) >= 10 else (d or '')


def evaluar(a, r, rank, hoy):
    """Devuelve (cumple: bool|None, valorActual: str, texto: str, clave: str|None). None = sin dato."""
    tipo, op, val = a.get('tipo'), a.get('op'), num(a.get('valor'))
    t = a.get('t')
    if r is None:
        return None, '—', '', None
    mon = r.get('moneda') or 'ARS'
    precio = num(r.get('precio'))
    if tipo == 'precio':
        if precio is None or val is None:
            return None, '—', '', None
        ok = precio >= val if op == 'mayor' else precio <= val
        return ok, fpx(precio, mon), f"{t} {'superó' if op == 'mayor' else 'bajó de'} {fpx(val, mon)}: ahora {fpx(precio, mon)}", None
    if tipo == 'cambio':
        ref = num(a.get('ref'))
        if precio is None or not ref or val is None:
            return None, '—', '', None
        ch = (precio / ref - 1) * 100
        ok = ch >= val if op == 'sube' else ch <= -val
        return ok, f"{'+' if ch > 0 else ''}{fnum(ch, 1)}%", f"{t} {'subió' if ch >= 0 else 'bajó'} {fnum(abs(ch), 1)}% desde que creaste la alarma ({fpx(ref, mon)} → {fpx(precio, mon)})", None
    if tipo in ('pe', 'fpe'):
        x = num(r.get(tipo))
        lbl = 'P/E futuro' if tipo == 'fpe' else 'P/E'
        if x is None or x <= 0 or val is None:
            return None, '—', '', None
        ok = x >= val if op == 'mayor' else x <= val
        return ok, fnum(x, 1), f"{t}: {lbl} {fnum(x, 1)} ({'arriba' if op == 'mayor' else 'abajo'} de {fnum(val, 1)})", None
    if tipo == 'dist':
        x = num(r.get('dist'))
        if x is None or val is None:
            return None, '—', '', None
        return x <= -val, f"{fnum(x, 1)}%", f"{t} está {fnum(abs(x), 1)}% abajo de su máximo ({'histórico' if r.get('clase') == 'Cripto' else 'de 52 semanas'})", None
    if tipo == 'puntaje':
        x = num((r.get('sc') or {}).get('total'))
        if x is None or val is None:
            return None, '—', '', None
        ok = x >= val if op == 'mayor' else x <= val
        return ok, fnum(x, 0), f"{t}: puntaje del radar {fnum(x, 0)} ({'arriba' if op == 'mayor' else 'abajo'} de {fnum(val, 0)})", None
    if tipo == 'top10':
        ok = t in rank
        return ok, (f"puesto {rank.index(t) + 1}" if ok else 'fuera'), f"{t} entró al top 10 del radar (puesto {rank.index(t) + 1 if ok else '—'})", None
    if tipo == 'noticias':
        tono = num(r.get('tono'))
        if tono is None or not r.get('fechaNoticias'):
            return None, '—', '', None
        ok = tono <= -1 if op == 'neg' else tono >= 1
        clave = f"{r.get('fechaNoticias')}|{r.get('resumen') or ''}"[:300]
        return ok, f"tono {int(tono):+d}", f"Noticias {'negativas' if op == 'neg' else 'positivas'} de {t}: {r.get('resumen') or ''}", clave
    if tipo == 'resultados':
        pr = r.get('proxResultados')
        if not pr or val is None:
            return False, '—', '', None
        try:
            dd = (datetime.date.fromisoformat(pr[:10]) - datetime.date.fromisoformat(hoy[:10])).days
        except ValueError:
            return None, '—', '', None
        ok = 0 <= dd <= val
        return ok, fdate(pr), f"{t} presenta resultados el {fdate(pr)} ({'hoy' if dd == 0 else f'en {dd} días'})", pr
    return None, '—', '', None


def main():
    radar = json.load(open(sys.argv[1], encoding='utf-8'))
    hoy = sys.argv[3] if len(sys.argv) > 3 else datetime.datetime.now().isoformat()
    nombre = sys.argv[4] if len(sys.argv) > 4 else ''
    items, rank = radar.get('items') or {}, radar.get('ranking') or []
    disparadas, updates = [], {}
    for f in sorted(glob.glob(os.path.join(sys.argv[2], '**', '*.json'), recursive=True)):
        aid = os.path.splitext(os.path.basename(f))[0]
        a = json.load(open(f, encoding='utf-8'))
        if not isinstance(a, dict) or not a.get('activa'):
            continue
        alc = a.get('alcance') or 'uno'
        if alc == 'lista':
            miembros = [t for t in (a.get('ts') or []) if t]
        elif alc == 'cartera':
            miembros = [t for t, r in items.items() if r.get('tengo')]
        elif alc == 'top10':
            miembros = list(rank)
        elif alc == 'todos':
            miembros = list(items)
        else:
            miembros = [a['t']] if a.get('t') else []
        if not miembros:
            continue
        est = dict(a.get('estado') or {})
        por_old = est.get('por') or {}
        por = {k: dict(v) for k, v in por_old.items()}
        refs = dict(a.get('refs') or {})
        if alc == 'uno' and a.get('ref') and a['t'] not in refs:
            refs[a['t']] = a['ref']
        fired_here = []
        for t in miembros:
            r = items.get(t)
            pt = dict(por.get(t) or {})
            if r is not None and a.get('tipo') in ('precio', 'cambio') and r.get('dudoso'):
                continue
            ev = dict(a, t=t)
            if a.get('tipo') == 'cambio':
                ref = num(refs.get(t)) or num(pt.get('ref'))
                if not ref:
                    p0 = num((r or {}).get('precio'))
                    if p0:
                        pt['ref'] = p0
                        por[t] = pt
                    continue
                ev['ref'] = ref
            cumple, vact, texto, clave = evaluar(ev, r, rank, hoy)
            if cumple is None:
                continue
            prev = dict(pt)
            pt.update({'cumplia': bool(cumple), 'valorActual': vact})
            fire = False
            if cumple:
                if a.get('tipo') in UMBRAL:
                    fire = (not prev.get('cumplia')) if a.get('frec') == 'cruce' else (not prev.get('hecho'))
                else:
                    fire = clave is not None and clave != prev.get('ultimaClave')
            if fire:
                pt.update({'ultimaVez': hoy, 'veces': int(prev.get('veces') or 0) + 1})
                if clave is not None:
                    pt['ultimaClave'] = clave
                if a.get('tipo') in UMBRAL and a.get('frec') != 'cruce':
                    pt['hecho'] = True
                fired_here.append(t)
                disparadas.append({'id': aid, 't': t, 'texto': texto, 'valorActual': vact, 'nota': a.get('nota') or ''})
                est['ultimoTexto'] = texto
            por[t] = pt
        upd = {}
        if por != por_old or fired_here:
            est['por'] = por
            if fired_here:
                est['ultimaVez'] = hoy
                est['veces'] = int(est.get('veces') or 0) + len(fired_here)
            est['revisada'] = hoy
            upd['estado'] = est
        if fired_here and alc == 'uno' and a.get('tipo') in UMBRAL and a.get('frec') != 'cruce':
            upd['activa'] = False
        if upd:
            updates[aid] = upd
    out = {'disparadas': disparadas, 'updates': updates, 'asunto': None, 'html': None, 'texto': None}
    if disparadas:
        d = hoy[:10]
        out['asunto'] = (f"🔔 Alarma {disparadas[0]['t']} – Mis Finanzas ({fdate(d)})" if len(disparadas) == 1
                         else f"🔔 {len(disparadas)} alarmas – Mis Finanzas ({fdate(d)})")
        li = ''.join(f"<li style=\"margin:0 0 10px\"><b>{H.escape(x['texto'])}</b>"
                     + (f"<br><span style=\"color:#667\">Tu nota: {H.escape(x['nota'])}</span>" if x['nota'] else '') + '</li>'
                     for x in disparadas)
        saludo = f"Hola {H.escape(nombre)}" if nombre else 'Hola'
        out['html'] = (f"<div style=\"font-family:Arial,sans-serif;font-size:14px;color:#0b1b2b\"><p>{saludo}, se cumplieron estas alarmas que configuraste en Mis Finanzas:</p>"
                       f"<ul>{li}</ul><p>Datos del radar al {H.escape(str(radar.get('fecha') or d)[:16].replace('T', ' '))}. "
                       f"<a href=\"{APP}#alarmas\">Ver o cambiar tus alarmas</a></p>"
                       f"<p style=\"color:#667;font-size:12px\">Es un aviso automático, no una recomendación profesional. Las alarmas de “una sola vez” no te van a volver a avisar por estos activos.</p></div>")
        out['texto'] = 'Se cumplieron estas alarmas de Mis Finanzas:\n' + '\n'.join('- ' + x['texto'] for x in disparadas) + f"\n\n{APP}#alarmas"
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == '__main__':
    main()

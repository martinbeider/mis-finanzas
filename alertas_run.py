#!/usr/bin/env python3
"""Revisa las alarmas de cada usuario y le manda UN mail con las que se cumplieron (GitHub Actions).

Mail por SMTP (gratis con una cuenta de Gmail y una "contraseña de aplicación"): secrets MAIL_USER y MAIL_PASS.
Si el mail falla, no guarda los cambios de estado (así se reintenta en la próxima revisión).
Uso: python3 scripts/alertas_run.py [--dry]
"""
import datetime
import json
import os
import smtplib
import subprocess
import sys
import tempfile
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

sys.path.insert(0, os.path.dirname(__file__))
import sb  # noqa: E402

DRY = '--dry' in sys.argv
AR = datetime.timezone(datetime.timedelta(hours=-3))
HOY = datetime.datetime.now(AR).isoformat(timespec='seconds')
HERE = os.path.dirname(os.path.abspath(__file__))
log = lambda *a: print(*a, flush=True)  # noqa: E731


def send(to, subject, html, text):
    user, pw = os.environ.get('MAIL_USER'), os.environ.get('MAIL_PASS')
    if not user or not pw:
        raise RuntimeError('faltan los secrets MAIL_USER y MAIL_PASS')
    msg = MIMEMultipart('alternative')
    msg['Subject'], msg['From'], msg['To'] = subject, f'Mis Finanzas <{user}>', to
    msg.attach(MIMEText(text, 'plain', 'utf-8')); msg.attach(MIMEText(html, 'html', 'utf-8'))
    with smtplib.SMTP_SSL(os.environ.get('MAIL_HOST', 'smtp.gmail.com'), int(os.environ.get('MAIL_PORT', '465')), timeout=40) as s:
        s.login(user, pw); s.sendmail(user, [to], msg.as_string())


def main():
    mails = {u['id']: u['email'] for u in sb.users()}
    por_owner = {}
    for o, i, a in sb.user_coll('alertas'):
        por_owner.setdefault(o, {})[i] = a
    log(f'Usuarios con alarmas: {len(por_owner)}')
    for owner, alertas in por_owner.items():
        if not any(a.get('activa') for a in alertas.values()):
            continue
        radar = sb.user_get(owner, 'radar/actual')
        if not radar:
            log(f'  {owner[:8]}: sin radar todavía'); continue
        nombre = ((sb.user_get(owner, 'perfil/main') or {}).get('nombre') or (sb.user_get(owner, 'config/main') or {}).get('nombre') or '')
        with tempfile.TemporaryDirectory() as d:
            ad = os.path.join(d, 'alertas'); os.makedirs(ad)
            for i, a in alertas.items():
                json.dump(a, open(os.path.join(ad, f'{i}.json'), 'w', encoding='utf-8'), ensure_ascii=False)
            rp = os.path.join(d, 'radar.json'); json.dump(radar, open(rp, 'w', encoding='utf-8'), ensure_ascii=False)
            res = subprocess.run([sys.executable, os.path.join(HERE, 'alertas.py'), rp, ad, HOY, nombre], capture_output=True, text=True)
        if res.returncode != 0:
            log(f'  ! {owner[:8]}: {res.stderr[-600:]}'); continue
        out = json.loads(res.stdout)
        disp = out.get('disparadas') or []
        log(f'  {owner[:8]}: {sum(1 for a in alertas.values() if a.get("activa"))} activas, {len(disp)} disparadas')
        if DRY:
            continue
        if disp:
            to = mails.get(owner)
            try:
                send(to, out['asunto'], out['html'], out['texto']); log(f'    mail enviado a {to[:3]}…')
            except Exception as e:
                log(f'    ! no se pudo mandar el mail ({e}); se reintenta en la próxima revisión'); continue
        docs = {f'alertas/{i}': sb.deep_merge(alertas[i], upd) for i, upd in (out.get('updates') or {}).items()}
        if docs:
            sb.user_put(owner, docs)


if __name__ == '__main__':
    main()

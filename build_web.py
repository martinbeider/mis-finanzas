#!/usr/bin/env python3
"""Convierte la página del artefacto de claude.ai (index.html de "Mis Finanzas") en la versión web.

Uso: python3 tools/build_web.py <index_del_artefacto.html> index.html

Cambios (todos chicos; la app sigue siendo la misma):
- saca el envoltorio que agrega claude.ai alrededor del documento;
- carga supabase-js, config.js y js/backend.js antes del código de la app (backend.js imita window.claude.use);
- las alarmas van al mail de la persona que inició sesión;
- en Ajustes, la tarjeta del PIN se reemplaza por "Tu cuenta" (cerrar sesión, importar respaldo completo);
- el botón de mail de prueba se oculta (los mails salen de la revisión automática).
"""
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
s = open(src, encoding='utf-8').read()

# 1) envoltorio de claude.ai
i = s.find('<!DOCTYPE html>')
if i > 0:
    s = s[i:]
j = s.rfind('</html>')
s = s[:j + len('</html>')] + '\n'


def rep(old, new, count=1):
    global s
    n = s.count(old)
    if n != count:
        raise SystemExit(f'Esperaba {count} aparición(es) y hay {n}: {old[:80]!r}')
    s = s.replace(old, new)


# 2) backend
rep('<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>',
    '<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>\n'
    '<script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.min.js"></script>\n'
    '<script src="config.js"></script>\n<script src="js/backend.js"></script>\n'
    '<link rel="icon" href="icon.svg" type="image/svg+xml"><link rel="manifest" href="manifest.webmanifest">\n'
    '<meta name="theme-color" content="#0b1622">')

# 3) mail de alarmas = mail de la sesión
s = re.sub(r"const AL_MAIL = '[^']*';", "const AL_MAIL_F = () => window.MF_USER_EMAIL || 'tu mail';", s)
s = re.sub(r'\bAL_MAIL\b(?!_F)', 'AL_MAIL_F()', s)

# 4) tarjeta de cuenta en lugar del PIN
rep('<div class="sect">PIN de bloqueo</div>\n  <div class="card" id="pinCard">${pinCardHtml()}</div>',
    '${window.MF_WEB ? `<div class="sect">Tu cuenta</div><div class="card" id="acctCard">${window.MF.accountHtml()}</div>` : `<div class="sect">PIN de bloqueo</div>\n  <div class="card" id="pinCard">${pinCardHtml()}</div>`}')
rep('AFTER.ajustes = () => {\n  bindPinCard();', 'AFTER.ajustes = () => {\n  if (window.MF_WEB) window.MF.bindAccount(toast); else bindPinCard();')

# 5) mail de prueba de alarmas
rep('<div class="row" style="margin-top:14px"><button class="btn" id="alTest">Mandarme un mail de prueba</button><span class="hint" id="alTestMsg"></span></div>',
    '${window.MF_WEB ? \'<p class="hint" style="margin-top:12px">Los mails los manda la revisión automática todos los días a las 12:15 y 19:15.</p>\' : \'<div class="row" style="margin-top:14px"><button class="btn" id="alTest">Mandarme un mail de prueba</button><span class="hint" id="alTestMsg"></span></div>\'}')
rep("$('#alTest').onclick = async e => {", "if ($('#alTest')) $('#alTest').onclick = async e => {")

# 6) el botón de exportar a la web solo tiene sentido en claude.ai
rep('<button class="btn pri" id="exAll" type="button">Exportar todo para la web</button>', '')

# 7) textos que hablan de claude.ai
s = s.replace('Abrí esta página desde claude.ai con tu cuenta para guardar datos.', 'Iniciá sesión para guardar datos.')
s = s.replace("Abrí la app desde claude.ai para guardar alarmas.", "Iniciá sesión para guardar alarmas.")
s = s.replace("Abrí la app desde claude.ai para guardar", "Iniciá sesión para guardar")
s = s.replace("Abrí la app desde claude.ai para usar esta función", "Esta función no está disponible en la versión web")
s = s.replace('Una tarea programada corre una vez por día hábil', 'Una actualización automática corre una vez por día hábil')

open(dst, 'w', encoding='utf-8').write(s)
print('ok', dst, len(s))

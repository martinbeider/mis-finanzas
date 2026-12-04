# Mis Finanzas — versión web

Registro de finanzas personales: ingresos, gastos, inversiones en varias cuentas (CEDEARs, acciones, FCI, plazos fijos, cripto, bonos), gráficos, radar de inversiones y alarmas por mail.

- **Página:** GitHub Pages (gratis) → `https://<tu-usuario>.github.io/mis-finanzas/`
- **Datos y login:** Supabase (plan gratis). Cada usuario ve solo lo suyo (reglas RLS). Solo entran personas invitadas.
- **Automático y gratis (GitHub Actions):**
  - `Precios diarios` — días hábiles 18:23: precios de BYMA (data912), dólar MEP/CCL/oficial (dolarapi), FCI, plazo fijo e inflación (argentinadatos), cripto (CoinGecko), S&P 500 (stooq) y velas diarias para los gráficos.
  - `Radar` — todos los días 18:50 y cada vez que llegan noticias nuevas: recalcula el puntaje y el plan de cada usuario.
  - `Alarmas por mail` — 12:15 y 19:15: un solo mail por usuario con las alarmas que se cumplieron.
- **Con Claude (tareas programadas):** noticias, tono y datos de calidad de las empresas del Radar. La tarea sube `data/radar_raw.json` a este repositorio y eso dispara el workflow `Radar`.

## Estructura

| Ruta | Qué es |
|---|---|
| `index.html` | La app (se genera desde la versión de claude.ai con `tools/build_web.py`) |
| `js/backend.js` | Login y conexión con Supabase (imita la base de datos de los artefactos, así la app no cambia) |
| `config.js` | URL del proyecto de Supabase y clave pública `anon` |
| `supabase/schema.sql` | Tablas y reglas de seguridad |
| `scripts/` | Precios, radar y alarmas (Python, sin dependencias) |
| `data/fci_alias.json` | Nombre oficial de cada FCI que cargás (ticker → nombre en CAFCI) |
| `data/radar_raw.json` | Datos y noticias del radar que sube la tarea de Claude |

## Puesta en marcha

### 1. Supabase (base de datos + login)
1. Creá una cuenta en https://supabase.com → **New project** (región: São Paulo). Guardá la contraseña de la base.
2. **SQL Editor → New query**: pegá todo `supabase/schema.sql` y tocá **Run**.
3. **Authentication → Sign In / Providers → Email**: dejá Email activado y **desactivá "Allow new users to sign up"** (así solo entran invitados).
4. **Authentication → URL Configuration**: *Site URL* = `https://<tu-usuario>.github.io/mis-finanzas/` y agregalo también en *Redirect URLs*.
5. **Project Settings → API**: copiá *Project URL*, la clave **anon public** y la clave **service_role** (esta última es secreta).

### 2. GitHub (página + automatizaciones)
1. Cuenta en https://github.com y un repositorio **público** llamado `mis-finanzas`.
2. **Settings → Secrets and variables → Actions → New repository secret**:
   - `SUPABASE_URL` = Project URL
   - `SUPABASE_SERVICE_KEY` = clave service_role
   - `MAIL_USER` = tu Gmail, `MAIL_PASS` = una *contraseña de aplicación* de Google (https://myaccount.google.com/apppasswords, requiere verificación en 2 pasos)
3. En `config.js` poné la Project URL y la clave anon (es pública por diseño).
4. **Settings → Pages**: *Deploy from a branch* → `main` / `(root)`.
5. **Actions**: corré `Precios diarios` a mano una vez (Run workflow).

### 3. Entrar e importar tus datos
1. Supabase → **Authentication → Users → Invite user** con tu mail. Abrí el mail, elegí contraseña.
2. En la versión de claude.ai: **Ajustes → Respaldo → Exportar todo para la web** (descarga un .json).
3. En la web: **Ajustes → Tu cuenta → Importar respaldo completo** y elegí ese archivo.

### Invitar a alguien
Supabase → Authentication → Users → **Invite user**. Le llega un mail, elige su contraseña y empieza con su cartera vacía.

## Notas
- La clave `anon` de `config.js` es pública: lo que protege los datos son las reglas RLS del esquema. La `service_role` solo vive en los secrets de GitHub.
- GitHub pausa los workflows programados de un repo público sin actividad por 60 días; los commits de la tarea del radar lo mantienen activo.
- Si un FCI no aparece con precio, agregá su nombre oficial (como figura en CAFCI) en `data/fci_alias.json`.
- Los precios están en la misma unidad que cargaste: si una fuente publica 10, 100 o 1000 veces distinto (ej. VCP cada 1000 cuotapartes), se corrige solo.
- No es asesoramiento financiero.

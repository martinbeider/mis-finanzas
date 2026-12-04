/* Mis Finanzas — backend web.
 * 1) Portada, crear cuenta, entrar, recuperar contraseña (Supabase Auth, mail + contraseña).
 * 2) Bienvenida en 3 pasos la primera vez (nombre, preferencias, cuentas) y panel "Mi perfil".
 * 3) Reemplaza el runtime de los artefactos de claude.ai (window.claude.use('db'), 'user') por Supabase,
 *    con la misma API que usa la app: db.doc(path) / db.collection(path) con get, set, update, delete, add y onSnapshot.
 *    - Datos personales  → tabla user_docs (cada usuario ve solo lo suyo, por RLS).
 *    - Datos de mercado  → tabla market_docs (precios, velas, IPC), solo lectura; los escribe GitHub Actions.
 *    Una colección que existe en las dos (ej. 'precios': mercado + 'precios/manual' personal) se ve mezclada.
 *    Los cambios de otros dispositivos llegan por consulta periódica (cada 30 s con la pestaña visible).
 * Perfil: documento 'perfil/main' = {nombre, moneda, tema, perfilInversor, creado}; las cuentas viven en 'config/main'.cuentas.
 */
(() => {
  'use strict';
  const CFG = window.MF_CONFIG || {};
  const MARKET = new Set(['precios', 'macro', 'velas']);
  const POLL_MS = 30000;
  const BASE = location.origin + location.pathname;
  window.MF_WEB = true;

  const BANCOS = ['Galicia', 'Santander', 'BBVA', 'Macro', 'Nación', 'Provincia', 'ICBC', 'Brubank', 'Mercado Pago', 'Ualá', 'Naranja X',
                  'Cocos', 'IOL', 'Balanz', 'Bull Market', 'PPI', 'Allaria', 'Binance', 'Lemon', 'Belo', 'Efectivo'];
  const PERFILES = {
    conservador: { l: 'Conservador', d: 'Priorizo no perder: más liquidez y renta fija.' },
    moderado: { l: 'Moderado', d: 'Equilibrio entre crecer y cuidar lo que tengo.' },
    largo: { l: 'Largo plazo', d: 'No necesito la plata pronto; busco crecer con los años.' },
  };

  let sb = null, session = null, readyResolve;
  const ready = new Promise(r => (readyResolve = r));
  const uid = () => session && session.user.id;
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const $id = id => document.getElementById(id);
  const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
  const initials = n => (String(n || '').trim().split(/\s+/).filter(Boolean).slice(0, 2).map(w => w[0].toUpperCase()).join('') || '?');

  // ---------- estilos ----------
  const css = `
  .mf-root{position:fixed;inset:0;z-index:100;overflow-y:auto;background:#0a1520;color:#e6edf3;font:15px/1.5 "Plus Jakarta Sans",system-ui,-apple-system,sans-serif;-webkit-font-smoothing:antialiased}
  .mf-root *{box-sizing:border-box}
  .mf-bg{position:absolute;inset:0;pointer-events:none;background:radial-gradient(900px 520px at 75% -10%,rgba(20,184,166,.22),transparent 65%),radial-gradient(700px 500px at -10% 30%,rgba(14,116,144,.18),transparent 60%)}
  .mf-wrap{position:relative;max-width:1120px;margin:0 auto;padding:0 20px}
  .mf-top{display:flex;align-items:center;gap:12px;padding:18px 0}
  .mf-brand{display:flex;align-items:center;gap:10px;font:600 18px Sora,system-ui,sans-serif;color:#fff;letter-spacing:-.01em}
  .mf-logo{width:32px;height:32px;border-radius:10px;background:linear-gradient(135deg,#14b8a6,#0e7490);display:inline-flex;align-items:center;justify-content:center;box-shadow:0 6px 18px -6px rgba(20,184,166,.6)}
  .mf-sp{flex:1}
  .mf-btn{border:0;border-radius:10px;padding:10px 16px;font:600 14px inherit;font-family:inherit;cursor:pointer;transition:transform .12s,background .15s,opacity .15s}
  .mf-btn:active{transform:scale(.97)} .mf-btn:disabled{opacity:.55;cursor:default}
  .mf-pri{background:#14b8a6;color:#03211d} .mf-pri:hover{background:#2dd4bf}
  .mf-ghost{background:transparent;color:#cfe3ea;box-shadow:inset 0 0 0 1px rgba(255,255,255,.18)} .mf-ghost:hover{background:rgba(255,255,255,.06)}
  .mf-danger{background:#b42318;color:#fff} .mf-danger:hover{background:#d0342a}
  .mf-hero{display:grid;grid-template-columns:1.15fr .85fr;gap:48px;align-items:center;padding:40px 0 56px}
  .mf-eyebrow{display:inline-flex;gap:8px;align-items:center;font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:#5eead4;background:rgba(20,184,166,.12);padding:6px 10px;border-radius:999px}
  .mf-h1{font:700 clamp(32px,5vw,52px)/1.08 Sora,system-ui,sans-serif;letter-spacing:-.025em;margin:16px 0 14px;color:#fff}
  .mf-h1 em{font-style:normal;background:linear-gradient(90deg,#5eead4,#22d3ee);-webkit-background-clip:text;background-clip:text;color:transparent}
  .mf-lead{font-size:17px;color:#a9bcc8;max-width:540px;margin:0 0 24px}
  .mf-ctas{display:flex;gap:10px;flex-wrap:wrap}
  .mf-note{margin-top:14px;font-size:13px;color:#7f93a1}
  .mf-card{background:rgba(18,34,51,.92);border:1px solid rgba(255,255,255,.08);border-radius:18px;padding:24px;box-shadow:0 30px 70px -30px rgba(0,0,0,.7);backdrop-filter:blur(6px)}
  .mf-card h2{font:600 20px Sora,system-ui,sans-serif;margin:0 0 4px;color:#fff}
  .mf-card p.s{margin:0 0 14px;color:#91a5b3;font-size:13.5px}
  .mf-tabs{display:flex;background:#0b1622;border-radius:10px;padding:3px;margin-bottom:16px}
  .mf-tabs button{flex:1;border:0;background:none;color:#91a5b3;padding:8px;border-radius:8px;font:600 13.5px inherit;font-family:inherit;cursor:pointer}
  .mf-tabs button.on{background:#1b3247;color:#fff}
  .mf-l{display:block;font-size:12.5px;color:#9fb0c0;margin:12px 0 5px}
  .mf-in{width:100%;padding:11px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:#0b1622;color:#e8eef4;font:inherit}
  .mf-in:focus{outline:2px solid #14b8a6;border-color:transparent}
  .mf-full{width:100%;margin-top:16px}
  .mf-lnk{background:none;border:0;color:#7dd3c8;font:inherit;font-size:13px;cursor:pointer;padding:0}
  .mf-lnk:hover{text-decoration:underline}
  .mf-msg{min-height:18px;margin-top:10px;font-size:13px}
  .mf-msg.err{color:#f59e9b} .mf-msg.ok{color:#5eead4}
  .mf-mock{margin-top:28px;background:linear-gradient(180deg,rgba(255,255,255,.05),rgba(255,255,255,.02));border:1px solid rgba(255,255,255,.08);border-radius:16px;padding:16px;max-width:540px}
  .mf-mock .k{display:flex;gap:10px}
  .mf-mock .k div{flex:1;background:rgba(10,21,32,.7);border-radius:10px;padding:10px 12px}
  .mf-mock .k b{display:block;color:#fff;font:600 17px Sora,system-ui,sans-serif}
  .mf-mock .k span{font-size:11.5px;color:#8aa0ae}
  .mf-sec{padding:56px 0;border-top:1px solid rgba(255,255,255,.06)}
  .mf-sec h3{font:600 26px Sora,system-ui,sans-serif;margin:0 0 8px;color:#fff;letter-spacing:-.015em}
  .mf-sec .sub{color:#91a5b3;margin:0 0 28px}
  .mf-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
  .mf-feat{background:rgba(18,34,51,.7);border:1px solid rgba(255,255,255,.07);border-radius:14px;padding:18px}
  .mf-feat .ic{width:36px;height:36px;border-radius:10px;background:rgba(20,184,166,.14);color:#5eead4;display:flex;align-items:center;justify-content:center;margin-bottom:10px}
  .mf-feat b{display:block;color:#fff;margin-bottom:4px}
  .mf-feat p{margin:0;color:#94a8b6;font-size:13.5px}
  .mf-steps{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;counter-reset:s}
  .mf-steps div{padding:16px 18px;border-radius:14px;background:rgba(255,255,255,.03);border:1px dashed rgba(255,255,255,.12)}
  .mf-steps div::before{counter-increment:s;content:counter(s);display:inline-flex;width:26px;height:26px;border-radius:50%;background:#14b8a6;color:#03211d;font-weight:700;align-items:center;justify-content:center;margin-bottom:8px}
  .mf-steps b{display:block;color:#fff} .mf-steps p{margin:4px 0 0;color:#94a8b6;font-size:13.5px}
  .mf-foot{padding:28px 0 40px;color:#6f8394;font-size:12.5px;border-top:1px solid rgba(255,255,255,.06);display:flex;gap:12px;flex-wrap:wrap}
  .mf-center{min-height:100%;display:flex;align-items:center;justify-content:center;padding:24px 16px}
  .mf-wide{width:100%;max-width:560px}
  .mf-prog{display:flex;gap:6px;margin-bottom:18px}
  .mf-prog i{flex:1;height:4px;border-radius:4px;background:rgba(255,255,255,.12)} .mf-prog i.on{background:#14b8a6}
  .mf-opts{display:grid;gap:8px}
  .mf-opt{display:flex;gap:12px;align-items:flex-start;text-align:left;width:100%;padding:12px 14px;border-radius:12px;border:1px solid rgba(255,255,255,.12);background:#0b1622;color:#e6edf3;cursor:pointer;font:inherit}
  .mf-opt.on{border-color:#14b8a6;box-shadow:inset 0 0 0 1px #14b8a6;background:rgba(20,184,166,.08)}
  .mf-opt b{display:block} .mf-opt small{color:#91a5b3}
  .mf-seg{display:inline-flex;background:#0b1622;border-radius:10px;padding:3px;gap:3px}
  .mf-seg button{border:0;background:none;color:#9fb0c0;padding:7px 12px;border-radius:8px;font:600 13px inherit;font-family:inherit;cursor:pointer}
  .mf-seg button.on{background:#1b3247;color:#fff}
  .mf-chips{display:flex;flex-wrap:wrap;gap:6px}
  .mf-chip{border:1px solid rgba(255,255,255,.14);background:#0b1622;color:#cfdbe3;border-radius:999px;padding:6px 12px;font:13px inherit;font-family:inherit;cursor:pointer}
  .mf-chip.on{background:rgba(20,184,166,.16);border-color:#14b8a6;color:#fff}
  .mf-chip .x{margin-left:6px;opacity:.7}
  .mf-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
  .mf-actions{display:flex;gap:8px;justify-content:space-between;align-items:center;margin-top:20px}
  .mf-panel{position:fixed;inset:0;z-index:90;background:rgba(3,10,16,.6);backdrop-filter:blur(4px);display:flex;justify-content:flex-end}
  .mf-drawer{width:100%;max-width:520px;height:100%;overflow-y:auto;background:#0f1d2b;color:#e6edf3;font:14.5px/1.5 "Plus Jakarta Sans",system-ui,sans-serif;box-shadow:-20px 0 60px -20px rgba(0,0,0,.6);animation:mfIn .22s ease both}
  @keyframes mfIn{from{transform:translateX(24px);opacity:0}to{transform:none;opacity:1}}
  .mf-dh{position:sticky;top:0;z-index:1;display:flex;align-items:center;gap:12px;padding:18px 20px;background:#0f1d2b;border-bottom:1px solid rgba(255,255,255,.07)}
  .mf-av{width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#14b8a6,#0e7490);color:#fff;font:600 16px Sora,system-ui,sans-serif;display:flex;align-items:center;justify-content:center;flex:none}
  .mf-dh .n{font:600 16px Sora,system-ui,sans-serif} .mf-dh .m{font-size:12.5px;color:#8ea2b1}
  .mf-x{margin-left:auto;background:none;border:0;color:#9fb0c0;font-size:22px;cursor:pointer;line-height:1}
  .mf-box{margin:16px 20px;padding:16px;border-radius:14px;background:#122233;border:1px solid rgba(255,255,255,.07)}
  .mf-box h4{margin:0 0 2px;font:600 14.5px Sora,system-ui,sans-serif;color:#fff}
  .mf-box .h{margin:0 0 10px;font-size:12.5px;color:#8ea2b1}
  .mf-zone{border-color:rgba(240,80,70,.35)}
  #mfAvatar{display:inline-flex;align-items:center;gap:8px;border:0;background:none;cursor:pointer;padding:2px 4px;border-radius:999px;color:inherit;font:inherit}
  #mfAvatar .c{width:32px;height:32px;border-radius:50%;background:linear-gradient(135deg,#14b8a6,#0e7490);color:#fff;font:600 13px Sora,system-ui,sans-serif;display:flex;align-items:center;justify-content:center}
  #mfAvatar .t{font-size:13px;font-weight:600;max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  @media (max-width:860px){.mf-hero{grid-template-columns:1fr;gap:28px;padding-top:20px}.mf-grid,.mf-steps{grid-template-columns:1fr}.mf-top .mf-hide{display:none}#mfAvatar .t{display:none}}
  `;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  const ICON = {
    logo: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/></svg>',
    wallet: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="6" width="18" height="14" rx="2"/><path d="M16 13h2M3 10h18"/></svg>',
    chart: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18"/><path d="M7 14l4-4 3 3 5-6"/></svg>',
    bolt: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>',
    radar: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 12l6-6"/></svg>',
    bell: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10 21a2 2 0 0 0 4 0"/></svg>',
    lock: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  };
  const brand = `<div class="mf-brand"><span class="mf-logo">${ICON.logo}</span>Mis Finanzas</div>`;

  function root(){ let el = $id('mfRoot'); if (!el){ el = document.createElement('div'); el.id = 'mfRoot'; el.className = 'mf-root'; document.body.appendChild(el); } document.body.style.overflow = 'hidden'; return el; }
  function closeRoot(){ const el = $id('mfRoot'); if (el) el.remove(); document.body.style.overflow = ''; }
  const msg = (el, t, ok) => { if (!el) return; el.className = 'mf-msg ' + (ok ? 'ok' : 'err'); el.textContent = t; };
  const authErr = e => {
    const m = String((e && e.message) || e || '');
    if (/invalid login/i.test(m)) return 'Mail o contraseña incorrectos.';
    if (/not confirmed/i.test(m)) return 'Todavía no confirmaste tu mail. Buscá el mail de Mis Finanzas (revisá spam).';
    if (/already registered|already been registered/i.test(m)) return 'Ya hay una cuenta con ese mail. Probá entrar o recuperar la contraseña.';
    if (/signups not allowed|signup is disabled/i.test(m)) return 'Por ahora no se pueden crear cuentas nuevas.';
    if (/rate limit|too many/i.test(m)) return 'Demasiados intentos seguidos. Esperá unos minutos y probá de nuevo.';
    if (/password/i.test(m) && /6|8|short|weak/i.test(m)) return 'La contraseña es muy corta o débil (mínimo 8 caracteres).';
    return m || 'Algo salió mal. Probá de nuevo.';
  };

  // ---------- portada + acceso ----------
  function authCard(mode, note){
    if (mode === 'check') return `<div class="mf-card"><h2>Revisá tu mail</h2><p class="s">${note || ''}</p>
      <p class="s">Tocá el link del mail para confirmar tu cuenta y vas a entrar directo. Si no llega en unos minutos, revisá spam o promociones.</p>
      <button class="mf-lnk" data-go="login">← Volver a entrar</button></div>`;
    if (mode === 'forgot') return `<div class="mf-card"><h2>Recuperar contraseña</h2><p class="s">Te mandamos un link para elegir una nueva.</p>
      <form id="mfF"><label class="mf-l">Tu mail</label><input class="mf-in" id="mfE" type="email" autocomplete="email" required>
      <button class="mf-btn mf-pri mf-full" type="submit">Mandarme el link</button><div class="mf-msg" id="mfM"></div></form>
      <button class="mf-lnk" data-go="login">← Volver</button></div>`;
    if (mode === 'newpass') return `<div class="mf-card"><h2>Nueva contraseña</h2><p class="s">${note || 'Elegí una contraseña nueva.'}</p>
      <form id="mfF"><label class="mf-l">Contraseña nueva (mínimo 8 caracteres)</label><input class="mf-in" id="mfP1" type="password" autocomplete="new-password" required minlength="8">
      <label class="mf-l">Repetir contraseña</label><input class="mf-in" id="mfP2" type="password" autocomplete="new-password" required minlength="8">
      <button class="mf-btn mf-pri mf-full" type="submit">Guardar y entrar</button><div class="mf-msg" id="mfM"></div></form></div>`;
    const sign = mode === 'signup';
    return `<div class="mf-card" id="mfCard">
      <div class="mf-tabs"><button data-go="login" class="${sign ? '' : 'on'}">Entrar</button><button data-go="signup" class="${sign ? 'on' : ''}">Crear cuenta</button></div>
      <h2>${sign ? 'Creá tu cuenta' : 'Bienvenido de nuevo'}</h2><p class="s">${note ? esc(note) : sign ? 'Gratis. Tus datos los ves solo vos.' : 'Entrá con tu mail y contraseña.'}</p>
      <form id="mfF">
        ${sign ? '<label class="mf-l">Tu nombre</label><input class="mf-in" id="mfN" autocomplete="given-name" required maxlength="40">' : ''}
        <label class="mf-l">Mail</label><input class="mf-in" id="mfE" type="email" autocomplete="email" required>
        <label class="mf-l">Contraseña${sign ? ' (mínimo 8 caracteres)' : ''}</label><input class="mf-in" id="mfP" type="password" autocomplete="${sign ? 'new-password' : 'current-password'}" required ${sign ? 'minlength="8"' : ''}>
        <button class="mf-btn mf-pri mf-full" type="submit">${sign ? 'Crear cuenta' : 'Entrar'}</button><div class="mf-msg" id="mfM"></div>
      </form>
      ${sign ? '' : '<button class="mf-lnk" data-go="forgot">Olvidé mi contraseña</button>'}</div>`;
  }

  function showLanding(mode, note){
    const el = root();
    if (!sb){ el.innerHTML = `<div class="mf-center"><div class="mf-card">${brand}<p class="s" style="margin-top:12px">Falta configurar la conexión con la base de datos (archivo <b>config.js</b>).</p></div></div>`; return; }
    if (mode === 'newpass'){
      el.innerHTML = `<div class="mf-bg"></div><div class="mf-center"><div class="mf-wide" style="max-width:420px"><div style="margin-bottom:16px">${brand}</div>${authCard('newpass', note)}</div></div>`;
      bindAuth(el, 'newpass'); return;
    }
    const feat = (ic, t, d) => `<div class="mf-feat"><div class="ic">${ICON[ic]}</div><b>${t}</b><p>${d}</p></div>`;
    el.innerHTML = `<div class="mf-bg"></div><div class="mf-wrap">
      <div class="mf-top">${brand}<span class="mf-sp"></span><button class="mf-btn mf-ghost mf-hide" data-go="login" data-scroll>Entrar</button><button class="mf-btn mf-pri" data-go="signup" data-scroll>Crear cuenta</button></div>
      <section class="mf-hero">
        <div>
          <span class="mf-eyebrow">Finanzas personales · Argentina</span>
          <h1 class="mf-h1">Todas tus cuentas e inversiones, <em>en un solo lugar.</em></h1>
          <p class="mf-lead">Registrá ingresos, gastos e inversiones de todos tus bancos y brokers. Mirá cuánto tenés en pesos y en dólares, cuánto ganaste y en qué conviene poner lo próximo.</p>
          <div class="mf-ctas"><button class="mf-btn mf-pri" data-go="signup" data-scroll>Empezar gratis</button><button class="mf-btn mf-ghost" data-go="login" data-scroll>Ya tengo cuenta</button></div>
          <p class="mf-note">CEDEARs, acciones, FCI, plazos fijos, bonos y cripto · Precios automáticos todos los días</p>
          <div class="mf-mock" aria-hidden="true">
            <div class="k"><div><span>Patrimonio</span><b>US$ 12.480</b></div><div><span>Este mes</span><b style="color:#5eead4">+3,2%</b></div><div><span>Ahorro</span><b>41%</b></div></div>
            <svg viewBox="0 0 500 110" style="width:100%;height:auto;margin-top:12px"><defs><linearGradient id="mfg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#14b8a6" stop-opacity=".45"/><stop offset="1" stop-color="#14b8a6" stop-opacity="0"/></linearGradient></defs>
              <path d="M0 92 L40 86 L80 88 L120 74 L160 78 L200 62 L240 66 L280 50 L320 54 L360 38 L400 42 L440 26 L500 18 L500 110 L0 110Z" fill="url(#mfg)"/>
              <path d="M0 92 L40 86 L80 88 L120 74 L160 78 L200 62 L240 66 L280 50 L320 54 L360 38 L400 42 L440 26 L500 18" fill="none" stroke="#2dd4bf" stroke-width="2.5" stroke-linejoin="round"/>
              <path d="M0 96 L100 90 L200 82 L300 74 L400 66 L500 58" fill="none" stroke="#6b8090" stroke-width="1.6" stroke-dasharray="5 5"/></svg>
            <div style="font-size:11px;color:#6f8394;margin-top:4px">Ejemplo ilustrativo</div>
          </div>
        </div>
        <div id="mfAuthSlot">${authCard(mode || 'login', note)}</div>
      </section>
      <section class="mf-sec"><h3>Lo que podés hacer</h3><p class="sub">Pensada para quien invierte desde Argentina con varias cuentas.</p>
        <div class="mf-grid">
          ${feat('wallet', 'Todas tus cuentas', 'Bancos, brokers y billeteras, cada una con su saldo en pesos y en dólares. Transferencias sin duplicar.')}
          ${feat('bolt', 'Precios solos', 'CEDEARs, acciones, FCI, cripto, dólar MEP e inflación se actualizan todos los días hábiles.')}
          ${feat('chart', 'Gráficos claros', 'Patrimonio contra lo aportado, gastos por categoría, tasa de ahorro y tu cartera contra el dólar, la inflación y el S&P 500.')}
          ${feat('radar', 'Radar de inversiones', 'Un puntaje según precio, calidad y lo que le falta a tu cartera, con tu perfil de inversor.')}
          ${feat('bell', 'Alarmas por mail', 'Avisos cuando algo cruza un precio, cae desde su máximo o tiene noticias importantes.')}
          ${feat('lock', 'Tus datos, privados', 'Cada usuario ve solo lo suyo. Podés borrar tu cuenta y todos tus datos cuando quieras.')}
        </div></section>
      <section class="mf-sec"><h3>Empezar lleva 2 minutos</h3><p class="sub">Sin conectar tu banco: vos cargás lo que querés.</p>
        <div class="mf-steps"><div><b>Creá tu cuenta</b><p>Con tu mail y una contraseña.</p></div><div><b>Elegí tus cuentas</b><p>Los bancos y brokers que usás, y tu perfil de inversor.</p></div><div><b>Cargá tus movimientos</b><p>Ingresos, gastos e inversiones. El resto se calcula solo.</p></div></div>
      </section>
      <div class="mf-foot"><span>Mis Finanzas</span><span>·</span><span>No es asesoramiento financiero.</span><span>·</span><span>Los precios son de cierre, no en tiempo real.</span></div>
    </div>`;
    bindAuth(el, mode || 'login');
  }

  function swapCard(mode, note){
    const slot = $id('mfAuthSlot');
    if (!slot) return showLanding(mode, note);
    slot.innerHTML = authCard(mode, note);
    bindAuth($id('mfRoot'), mode);
  }

  function bindAuth(el, mode){
    el.querySelectorAll('[data-go]').forEach(b => b.onclick = () => {
      swapCard(b.dataset.go);
      if (b.hasAttribute('data-scroll') || window.innerWidth < 860){ const s = $id('mfAuthSlot'); if (s) s.scrollIntoView({behavior: 'smooth', block: 'center'}); }
      setTimeout(() => { const f = $id('mfN') || $id('mfE') || $id('mfP1'); if (f) f.focus({preventScroll: true}); }, 250);
    });
    const f = $id('mfF'); if (!f) return;
    const m = $id('mfM');
    f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector('button[type=submit]'); b.disabled = true; msg(m, '', true);
      try {
        if (mode === 'login'){
          const { data, error } = await sb.auth.signInWithPassword({ email: $id('mfE').value.trim(), password: $id('mfP').value });
          if (error) throw error;
          session = data.session; await afterLogin();
        } else if (mode === 'signup'){
          const nombre = $id('mfN').value.trim(), email = $id('mfE').value.trim(), pass = $id('mfP').value;
          if (pass.length < 8) throw new Error('La contraseña tiene que tener al menos 8 caracteres.');
          const { data, error } = await sb.auth.signUp({ email, password: pass, options: { data: { nombre }, emailRedirectTo: BASE } });
          if (error) throw error;
          if (data.user && Array.isArray(data.user.identities) && !data.user.identities.length) throw new Error('already registered');
          if (data.session){ session = data.session; await afterLogin(); }
          else swapCard('check', `Te mandamos un mail a <b>${esc(email)}</b>.`);
        } else if (mode === 'forgot'){
          const { error } = await sb.auth.resetPasswordForEmail($id('mfE').value.trim(), { redirectTo: BASE });
          if (error) throw error;
          msg(m, 'Listo: si hay una cuenta con ese mail, te llega el link en unos minutos (revisá spam).', true);
        } else if (mode === 'newpass'){
          const p1 = $id('mfP1').value, p2 = $id('mfP2').value;
          if (p1.length < 8) throw new Error('Mínimo 8 caracteres.');
          if (p1 !== p2) throw new Error('Las contraseñas no coinciden.');
          const { error } = await sb.auth.updateUser({ password: p1 });
          if (error) throw error;
          history.replaceState(null, '', location.pathname);
          if (started){ closeRoot(); window.MF_toast && window.MF_toast('Contraseña cambiada'); } else await afterLogin();
        }
      } catch (err) { msg(m, authErr(err)); }
      b.disabled = false;
    };
  }

  // ---------- perfil ----------
  let perfil = null;
  async function loadPerfil(){
    const { data } = await sb.from('user_docs').select('path,data').in('path', ['perfil/main', 'config/main']);
    const by = Object.fromEntries((data || []).map(r => [r.path, r.data]));
    return { perfil: by['perfil/main'] || null, config: by['config/main'] || null };
  }
  async function savePerfil(p, cuentas){
    const now = new Date().toISOString();
    const rows = [{ owner: uid(), path: 'perfil/main', coll: 'perfil', data: { ...p, actualizado: now, creado: p.creado || now } }];
    if (cuentas){
      const cur = (await loadPerfil()).config || {};
      rows.push({ owner: uid(), path: 'config/main', coll: 'config', data: { ...cur, cuentas } });
    }
    const { error } = await sb.from('user_docs').upsert(rows, { onConflict: 'owner,path' });
    if (error) throw new Error(error.message);
    perfil = rows[0].data;
    applyPrefs(perfil);
    try { localStorage.setItem('mf.prefsUid', uid()); } catch (e) {}
  }
  function applyPrefs(p){
    try {
      if (p.moneda) localStorage.setItem('fin.cur', p.moneda);
      if (p.tema === 'light' || p.tema === 'dark') localStorage.setItem('fin.theme', p.tema); else if (p.tema === 'auto') localStorage.removeItem('fin.theme');
    } catch (e) {}
  }

  function onboarding(pre){
    const el = root();
    const s = { step: 1, nombre: pre.nombre || '', moneda: 'USD', tema: 'auto', perfilInversor: 'largo', cuentas: [...(pre.cuentas || [])] };
    const draw = () => {
      const prog = `<div class="mf-prog">${[1, 2, 3].map(i => `<i class="${i <= s.step ? 'on' : ''}"></i>`).join('')}</div>`;
      let body = '';
      if (s.step === 1) body = `<h2>¡Bienvenido a Mis Finanzas!</h2><p class="s">Empecemos por lo básico. ¿Cómo te llamás?</p>
        <label class="mf-l">Nombre</label><input class="mf-in" id="obN" value="${esc(s.nombre)}" maxlength="40" autocomplete="given-name">
        <p class="s" style="margin-top:10px">Lo usamos para saludarte y en los mails de alarmas.</p>`;
      if (s.step === 2) body = `<h2>Tus preferencias</h2><p class="s">Las podés cambiar cuando quieras desde tu perfil.</p>
        <label class="mf-l">Ver los montos en</label><div class="mf-seg" id="obCur">${['USD', 'ARS'].map(c => `<button data-v="${c}" class="${s.moneda === c ? 'on' : ''}">${c === 'USD' ? 'Dólares' : 'Pesos'}</button>`).join('')}</div>
        <label class="mf-l">Tema</label><div class="mf-seg" id="obTema">${[['auto', 'Automático'], ['light', 'Claro'], ['dark', 'Oscuro']].map(([v, l]) => `<button data-v="${v}" class="${s.tema === v ? 'on' : ''}">${l}</button>`).join('')}</div>
        <label class="mf-l">Tu perfil de inversor</label><div class="mf-opts" id="obPerf">${Object.entries(PERFILES).map(([k, v]) => `<button class="mf-opt ${s.perfilInversor === k ? 'on' : ''}" data-v="${k}"><span><b>${v.l}</b><small>${v.d}</small></span></button>`).join('')}</div>`;
      if (s.step === 3) body = `<h2>¿Qué cuentas usás?</h2><p class="s">Bancos, brokers y billeteras donde tenés plata. Elegí todas las que quieras o agregá otras.</p>
        <div class="mf-chips" id="obCh">${[...new Set([...BANCOS, ...s.cuentas])].map(c => `<button class="mf-chip ${s.cuentas.includes(c) ? 'on' : ''}" data-v="${esc(c)}">${esc(c)}</button>`).join('')}</div>
        <div class="mf-row" style="margin-top:12px"><input class="mf-in" id="obAdd" placeholder="Otra (ej. Banco Ciudad)" maxlength="30" style="flex:1"><button class="mf-btn mf-ghost" id="obAddB">Agregar</button></div>`;
      el.innerHTML = `<div class="mf-bg"></div><div class="mf-center"><div class="mf-wide"><div style="margin-bottom:16px">${brand}</div><div class="mf-card">${prog}${body}
        <div class="mf-actions">${s.step > 1 ? '<button class="mf-btn mf-ghost" id="obBack">Atrás</button>' : '<span></span>'}<button class="mf-btn mf-pri" id="obNext">${s.step < 3 ? 'Siguiente' : 'Empezar'}</button></div><div class="mf-msg" id="obM"></div></div></div></div>`;
      const seg = (id, key) => { const g = $id(id); if (g) g.onclick = e => { const b = e.target.closest('[data-v]'); if (b){ s[key] = b.dataset.v; draw(); } }; };
      seg('obCur', 'moneda'); seg('obTema', 'tema'); seg('obPerf', 'perfilInversor');
      const ch = $id('obCh'); if (ch) ch.onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; const v = b.dataset.v; s.cuentas = s.cuentas.includes(v) ? s.cuentas.filter(x => x !== v) : [...s.cuentas, v]; draw(); };
      const add = () => { const i = $id('obAdd'); const v = i.value.trim(); if (v && !s.cuentas.includes(v)) s.cuentas.push(v); draw(); };
      if ($id('obAddB')) { $id('obAddB').onclick = add; $id('obAdd').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); add(); } }; }
      if ($id('obN')) { $id('obN').focus(); $id('obN').onkeydown = e => { if (e.key === 'Enter') $id('obNext').click(); }; }
      if ($id('obBack')) $id('obBack').onclick = () => { if ($id('obN')) s.nombre = $id('obN').value.trim(); s.step--; draw(); };
      $id('obNext').onclick = async () => {
        const m = $id('obM');
        if (s.step === 1){ s.nombre = $id('obN').value.trim(); if (!s.nombre) return msg(m, 'Poné tu nombre.'); }
        if (s.step === 3){
          if (!s.cuentas.length) return msg(m, 'Elegí al menos una cuenta.');
          const b = $id('obNext'); b.disabled = true;
          try { await savePerfil({ nombre: s.nombre, moneda: s.moneda, tema: s.tema, perfilInversor: s.perfilInversor }, s.cuentas); location.replace(location.pathname); }
          catch (e) { b.disabled = false; msg(m, 'No se pudo guardar: ' + e.message); }
          return;
        }
        s.step++; draw();
      };
    };
    draw();
  }

  // ---------- panel "Mi perfil" ----------
  async function openProfile(){
    const { config } = await loadPerfil();
    const p = { ...(perfil || {}) };
    let cuentas = [...((config && config.cuentas) || [])];
    const movs = (await db.collection('movs').get()).docs.map(d => d.data());
    const usada = c => movs.filter(m => m.cuenta === c || m.cuentaDest === c).length;
    const wrap = document.createElement('div'); wrap.className = 'mf-panel'; wrap.id = 'mfPanel'; document.body.appendChild(wrap);
    const close = () => wrap.remove();
    wrap.onclick = e => { if (e.target === wrap) close(); };
    const onKey = e => { if (e.key === 'Escape'){ close(); document.removeEventListener('keydown', onKey); } };
    document.addEventListener('keydown', onKey);
    const draw = () => {
      wrap.innerHTML = `<div class="mf-drawer">
        <div class="mf-dh"><div class="mf-av">${esc(initials(p.nombre))}</div><div><div class="n">${esc(p.nombre || 'Mi perfil')}</div><div class="m">${esc(session.user.email)}</div></div><button class="mf-x" id="pfX" aria-label="Cerrar">×</button></div>
        <div class="mf-box"><h4>Perfil</h4><p class="h">Se usa para saludarte y en los mails de alarmas.</p>
          <label class="mf-l">Nombre</label><input class="mf-in" id="pfN" value="${esc(p.nombre || '')}" maxlength="40"></div>
        <div class="mf-box"><h4>Preferencias</h4><p class="h">Se aplican al guardar.</p>
          <label class="mf-l">Moneda por defecto</label><div class="mf-seg" id="pfCur">${['USD', 'ARS'].map(c => `<button data-v="${c}" class="${(p.moneda || 'USD') === c ? 'on' : ''}">${c === 'USD' ? 'Dólares' : 'Pesos'}</button>`).join('')}</div>
          <label class="mf-l">Tema</label><div class="mf-seg" id="pfTema">${[['auto', 'Automático'], ['light', 'Claro'], ['dark', 'Oscuro']].map(([v, l]) => `<button data-v="${v}" class="${(p.tema || 'auto') === v ? 'on' : ''}">${l}</button>`).join('')}</div>
          <label class="mf-l">Perfil de inversor <span style="color:#6f8394">(define el plan del Radar)</span></label>
          <div class="mf-opts" id="pfPerf">${Object.entries(PERFILES).map(([k, v]) => `<button class="mf-opt ${(p.perfilInversor || 'largo') === k ? 'on' : ''}" data-v="${k}"><span><b>${v.l}</b><small>${v.d}</small></span></button>`).join('')}</div></div>
        <div class="mf-box"><h4>Tus cuentas</h4><p class="h">Bancos, brokers y billeteras. Una cuenta con movimientos no se puede quitar.</p>
          <div class="mf-chips" id="pfCh">${cuentas.map(c => `<button class="mf-chip on" data-v="${esc(c)}" title="Quitar">${esc(c)}<span class="x">×</span></button>`).join('')}</div>
          <div class="mf-row" style="margin-top:10px"><input class="mf-in" id="pfAdd" list="pfSug" placeholder="Agregar cuenta" maxlength="30" style="flex:1"><datalist id="pfSug">${BANCOS.filter(b => !cuentas.includes(b)).map(b => `<option value="${esc(b)}">`).join('')}</datalist><button class="mf-btn mf-ghost" id="pfAddB">Agregar</button></div>
          <div class="mf-msg" id="pfChM"></div></div>
        <div style="padding:0 20px"><button class="mf-btn mf-pri" id="pfSave" style="width:100%">Guardar cambios</button><div class="mf-msg" id="pfM"></div></div>
        <div class="mf-box"><h4>Cuenta y seguridad</h4>
          <label class="mf-l">Mail</label><div class="mf-row"><input class="mf-in" id="pfMail" type="email" value="${esc(session.user.email)}" style="flex:1"><button class="mf-btn mf-ghost" id="pfMailB">Cambiar</button></div>
          <label class="mf-l">Contraseña nueva</label><div class="mf-row"><input class="mf-in" id="pfP1" type="password" placeholder="Mínimo 8 caracteres" autocomplete="new-password" style="flex:1"><input class="mf-in" id="pfP2" type="password" placeholder="Repetir" autocomplete="new-password" style="flex:1"></div>
          <button class="mf-btn mf-ghost" id="pfPassB" style="margin-top:10px">Cambiar contraseña</button>
          <div class="mf-msg" id="pfSecM"></div>
          <button class="mf-btn mf-ghost" id="pfOut" style="width:100%;margin-top:6px">Cerrar sesión</button></div>
        <div class="mf-box mf-zone"><h4>Borrar mi cuenta</h4><p class="h">Borra tu usuario y todos tus datos (movimientos, alarmas, radar). No se puede deshacer. Antes podés bajar un respaldo en Ajustes.</p>
          <label class="mf-l">Para confirmar, escribí BORRAR</label><div class="mf-row"><input class="mf-in" id="pfDel" style="flex:1" autocomplete="off"><button class="mf-btn mf-danger" id="pfDelB">Borrar todo</button></div><div class="mf-msg" id="pfDelM"></div></div>
        <div style="height:24px"></div></div>`;
      $id('pfX').onclick = close;
      const keep = () => { p.nombre = $id('pfN').value.trim(); };
      const seg = (id, key, def) => { $id(id).onclick = e => { const b = e.target.closest('[data-v]'); if (b){ keep(); p[key] = b.dataset.v; draw(); } }; };
      seg('pfCur', 'moneda'); seg('pfTema', 'tema'); seg('pfPerf', 'perfilInversor');
      $id('pfCh').onclick = e => {
        const b = e.target.closest('[data-v]'); if (!b) return; const v = b.dataset.v; const n = usada(v);
        if (n) return msg($id('pfChM'), `“${v}” tiene ${n} movimiento${n > 1 ? 's' : ''}: no se puede quitar.`);
        if (cuentas.length === 1) return msg($id('pfChM'), 'Tiene que quedar al menos una cuenta.');
        keep(); cuentas = cuentas.filter(c => c !== v); draw();
      };
      const add = () => { const v = $id('pfAdd').value.trim(); if (!v) return; keep(); if (!cuentas.includes(v)) cuentas.push(v); draw(); };
      $id('pfAddB').onclick = add; $id('pfAdd').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); add(); } };
      $id('pfSave').onclick = async e => {
        keep(); if (!p.nombre) return msg($id('pfM'), 'Poné tu nombre.');
        e.target.disabled = true;
        try { await savePerfil({ nombre: p.nombre, moneda: p.moneda || 'USD', tema: p.tema || 'auto', perfilInversor: p.perfilInversor || 'largo', creado: p.creado }, cuentas); msg($id('pfM'), 'Guardado. Actualizando…', true); setTimeout(() => location.reload(), 500); }
        catch (err) { e.target.disabled = false; msg($id('pfM'), 'No se pudo guardar: ' + err.message); }
      };
      $id('pfMailB').onclick = async () => {
        const v = $id('pfMail').value.trim(); if (!v || v === session.user.email) return;
        const { error } = await sb.auth.updateUser({ email: v }, { emailRedirectTo: BASE });
        msg($id('pfSecM'), error ? authErr(error) : `Te mandamos un mail a ${v} para confirmar el cambio (y otro a tu mail actual).`, !error);
      };
      $id('pfPassB').onclick = async () => {
        const a = $id('pfP1').value, b = $id('pfP2').value;
        if (a.length < 8) return msg($id('pfSecM'), 'Mínimo 8 caracteres.');
        if (a !== b) return msg($id('pfSecM'), 'Las contraseñas no coinciden.');
        const { error } = await sb.auth.updateUser({ password: a });
        msg($id('pfSecM'), error ? authErr(error) : 'Contraseña cambiada.', !error);
        if (!error) { $id('pfP1').value = ''; $id('pfP2').value = ''; }
      };
      $id('pfOut').onclick = () => sb.auth.signOut();
      $id('pfDelB').onclick = async e => {
        if ($id('pfDel').value.trim().toUpperCase() !== 'BORRAR') return msg($id('pfDelM'), 'Escribí BORRAR para confirmar.');
        e.target.disabled = true; msg($id('pfDelM'), 'Borrando…', true);
        const { error } = await sb.rpc('borrar_mi_cuenta');
        if (error){ e.target.disabled = false; return msg($id('pfDelM'), 'No se pudo borrar: ' + error.message); }
        try { localStorage.removeItem('fin.cur'); localStorage.removeItem('fin.theme'); } catch (x) {}
        await sb.auth.signOut();
      };
    };
    draw();
  }

  function mountAvatar(){
    const host = document.querySelector('header .hwrap'); if (!host) return;
    let b = $id('mfAvatar');
    if (!b){ b = document.createElement('button'); b.id = 'mfAvatar'; b.title = 'Mi perfil'; b.onclick = openProfile; host.appendChild(b); }
    b.innerHTML = `<span class="c">${esc(initials(perfil && perfil.nombre))}</span><span class="t">${esc((perfil && perfil.nombre) || 'Mi perfil')}</span>`;
  }

  // ---------- arranque ----------
  let started = false;
  async function afterLogin(){
    const { perfil: pf, config } = await loadPerfil();
    perfil = pf;
    if (!perfil){
      const meta = (session.user.user_metadata || {});
      onboarding({ nombre: meta.nombre || (config && config.nombre) || '', cuentas: (config && config.cuentas) || [] });
      return;
    }
    // en un dispositivo nuevo, aplicar las preferencias guardadas (la app las lee al cargar)
    try {
      if (localStorage.getItem('mf.prefsUid') !== uid()){
        localStorage.setItem('mf.prefsUid', uid()); applyPrefs(perfil);
        if (perfil.moneda || (perfil.tema && perfil.tema !== 'auto')) { location.reload(); return; }
      }
    } catch (e) {}
    closeRoot();
    start();
  }
  function start(){
    if (started || !session) return; started = true;
    window.MF_USER_EMAIL = session.user.email;
    window.MF_USER_NAME = perfil && perfil.nombre;
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mountAvatar); else mountAvatar();
    readyResolve(true);
  }

  async function boot(){
    if (!window.supabase || !CFG.supabaseUrl || !CFG.supabaseAnonKey){ showLanding('login'); return; }
    sb = window.supabase.createClient(CFG.supabaseUrl, CFG.supabaseAnonKey, { auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true } });
    const h = location.hash;
    sb.auth.onAuthStateChange((ev, s) => {
      if (ev === 'PASSWORD_RECOVERY') { session = s; showLanding('newpass', 'Elegí una contraseña nueva.'); return; }
      if (ev === 'SIGNED_OUT') { location.replace(location.pathname); return; }
      if (s) session = s;
    });
    const { data } = await sb.auth.getSession();
    session = data.session;
    if (session && /type=recovery/.test(h)) { showLanding('newpass', 'Elegí una contraseña nueva.'); return; }
    if (session && /type=invite/.test(h)) { showLanding('newpass', '¡Bienvenido! Elegí una contraseña para tus próximos ingresos.'); return; }
    if (session) { if (/access_token=/.test(h)) history.replaceState(null, '', location.pathname); await afterLogin(); return; }
    const err = /error_description=([^&]+)/.exec(h);
    showLanding('login', err ? decodeURIComponent(err[1].replace(/\+/g, ' ')) + '. Pedí un mail nuevo con "Olvidé mi contraseña".' : '');
  }

  // ---------- documento / colección con la API del runtime ----------
  const cache = new Map();
  const loaded = new Set();
  const subs = new Map();
  const inflight = new Map();
  const splitPath = p => { const i = p.lastIndexOf('/'); return [p.slice(0, i), p.slice(i + 1)]; };
  const meta = { fromCache: false, hasPendingWrites: false };
  const err = (code, message) => ({ code, message });

  function docSnap(id, entry){ return { id, exists: !!entry, data: () => entry ? entry.data : undefined, metadata: meta }; }
  function querySnap(coll){
    const m = cache.get(coll) || new Map();
    const docs = [...m.keys()].sort().map(id => docSnap(id, m.get(id)));
    return { docs, size: docs.length, empty: !docs.length, docChanges: () => [], metadata: meta };
  }
  async function fetchColl(coll){
    if (inflight.has(coll)) return inflight.get(coll);
    const p = (async () => {
      const m = new Map();
      if (MARKET.has(coll)){
        const { data, error } = await sb.from('market_docs').select('path,data,version').eq('coll', coll).limit(5000);
        if (error) throw err('unavailable', error.message);
        data.forEach(r => m.set(splitPath(r.path)[1], { data: r.data, version: r.version, src: 'm' }));
      }
      const { data, error } = await sb.from('user_docs').select('path,data,version').eq('coll', coll).limit(5000);
      if (error) throw err('unavailable', error.message);
      data.forEach(r => m.set(splitPath(r.path)[1], { data: r.data, version: r.version, src: 'u' }));
      cache.set(coll, m); loaded.add(coll);
      return m;
    })();
    inflight.set(coll, p);
    try { return await p; } finally { inflight.delete(coll); }
  }
  function notify(coll){ (subs.get(coll) || []).forEach(fn => { try { fn(); } catch (e) { console.error(e); } }); }
  const sig = coll => JSON.stringify([...(cache.get(coll) || new Map()).entries()].map(([k, v]) => [k, v.version]));
  async function refreshAll(){
    if (document.hidden || !session) return;
    for (const coll of subs.keys()){
      try { const before = sig(coll); await fetchColl(coll); if (before !== sig(coll)) notify(coll); } catch (e) {}
    }
  }
  setInterval(refreshAll, POLL_MS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshAll(); });

  function subscribe(coll, fn, onErr){
    if (!subs.has(coll)) subs.set(coll, new Set());
    subs.get(coll).add(fn);
    (loaded.has(coll) ? Promise.resolve() : fetchColl(coll)).then(fn, e => onErr && onErr(e.code ? e : err('unavailable', String(e))));
    return () => { const s = subs.get(coll); if (s) s.delete(fn); };
  }
  function deepMerge(a, b){ const o = { ...(a || {}) }; for (const [k, v] of Object.entries(b || {})) o[k] = isObj(v) && isObj(o[k]) ? deepMerge(o[k], v) : v; return o; }

  async function write(path, data){
    if (!isObj(data)) throw err('invalid_argument', 'El documento tiene que ser un objeto');
    const json = JSON.parse(JSON.stringify(data));
    const { data: rows, error } = await sb.from('user_docs').upsert({ owner: uid(), path, coll: splitPath(path)[0], data: json }, { onConflict: 'owner,path' }).select('version');
    if (error) throw err(/quota|size/i.test(error.message) ? 'quota_exceeded' : 'unavailable', error.message);
    const [coll, id] = splitPath(path);
    if (!cache.has(coll)) cache.set(coll, new Map());
    cache.get(coll).set(id, { data: json, version: rows && rows[0] ? rows[0].version : 1, src: 'u' });
    notify(coll);
  }
  function checkPath(path, even){
    const segs = String(path).split('/');
    if (segs.some(s => !s || !/^[A-Za-z0-9_\-.~:@+]+$/.test(s) || s === '.' || s === '..')) throw new TypeError('Ruta inválida: ' + path);
    if ((segs.length % 2 === 0) !== even) throw new TypeError(`Ruta ${path}: ${segs.length} segmentos`);
  }
  function docRef(path){
    checkPath(path, true);
    const [coll, id] = splitPath(path);
    return {
      id, path,
      async get(){ const m = await fetchColl(coll); return docSnap(id, m.get(id)); },
      set: data => write(path, data),
      async update(patch){
        const m = await fetchColl(coll); const cur = m.get(id);
        if (!cur || cur.src !== 'u') throw err('invalid_argument', 'El documento no existe');
        return write(path, deepMerge(cur.data, patch));
      },
      async delete(){
        const { error } = await sb.from('user_docs').delete().eq('owner', uid()).eq('path', path);
        if (error) throw err('unavailable', error.message);
        const m = cache.get(coll); if (m && m.get(id) && m.get(id).src === 'u') m.delete(id);
        notify(coll);
      },
      async acquire(){ return { acquired: true, holder: 'web' }; },
      onSnapshot(next, onErr){ return subscribe(coll, () => next(docSnap(id, (cache.get(coll) || new Map()).get(id))), onErr); },
      collection: sub => collRef(path + '/' + sub),
    };
  }
  function collRef(path){
    checkPath(path, false);
    const q = {
      path,
      doc: id => docRef(path + '/' + (id || (Date.now().toString(36) + Math.random().toString(36).slice(2, 10)))),
      async add(data){ const r = q.doc(); await r.set(data); return r; },
      async get(){ await fetchColl(path); return querySnap(path); },
      onSnapshot(next, onErr){ return subscribe(path, () => next(querySnap(path)), onErr); },
      where(){ return q; }, orderBy(){ return q; }, limit(){ return q; },
    };
    return q;
  }
  const db = { doc: docRef, collection: collRef };
  const user = { id: async () => uid(), isOwner: async () => true, canEdit: async () => true, can: async () => true, email: () => session && session.user.email };

  window.claude = {
    async use(name){
      if (name === 'db'){ await ready; return db; }
      if (name === 'user'){ await ready; return user; }
      return null;
    }
  };
  window.MF = {
    signOut: () => sb && sb.auth.signOut(),
    email: () => session && session.user.email,
    openProfile,
    accountHtml(){
      return `<div class="sub">Entraste como <b>${esc((perfil && perfil.nombre) || '')}</b> (${esc(session && session.user.email)}). Tus datos los ves solo vos.</div>
        <div class="row" style="margin-top:10px;flex-wrap:wrap;gap:8px">
          <button class="btn pri" id="acProf">Abrir mi perfil</button>
          <label class="btn" style="display:inline-block">Importar respaldo completo<input type="file" id="acImp" accept=".json,application/json" hidden></label>
          <button class="btn danger" id="acOut">Cerrar sesión</button><span class="hint" id="acMsg"></span></div>
        <p class="hint">En tu perfil cambiás nombre, preferencias, cuentas, mail y contraseña. “Importar respaldo completo” trae lo que tenías en la versión de claude.ai; se puede repetir sin duplicar.</p>`;
    },
    bindAccount(toast){
      window.MF_toast = toast;
      const m = (t, ok) => { const e = $id('acMsg'); if (e){ e.textContent = t; e.style.color = ok ? 'var(--pos)' : 'var(--neg)'; } };
      const pr = $id('acProf'); if (pr) pr.onclick = openProfile;
      const o = $id('acOut'); if (o) o.onclick = () => window.MF.signOut();
      const f = $id('acImp'); if (f) f.onchange = async e => {
        const file = e.target.files[0]; if (!file) return;
        try { const n = await window.MF.importAll(JSON.parse(await file.text()), (a, b) => m(`Importando… ${a}/${b}`, true)); m(`Listo: ${n} documentos importados.`, true); toast && toast('Respaldo importado'); }
        catch (err2) { m('No se pudo importar: ' + err2.message); }
        e.target.value = '';
      };
    },
    async importAll(json, onProgress){
      const docs = json && json.docs; if (!isObj(docs)) throw new Error('El archivo no tiene el formato de respaldo completo.');
      // precios/manual y el historial diario viejo (precios/h-*) se guardan como propios y se ven junto con los del mercado
      const entries = Object.entries(docs).filter(([p]) => (!MARKET.has(p.split('/')[0]) || p === 'precios/manual' || p.startsWith('precios/h-')) && p !== 'perfil/main');
      const rows = entries.map(([path, data]) => ({ owner: uid(), path, coll: splitPath(path)[0], data }));
      for (let i = 0; i < rows.length; i += 200){
        const { error } = await sb.from('user_docs').upsert(rows.slice(i, i + 200), { onConflict: 'owner,path' });
        if (error) throw new Error(error.message);
        onProgress && onProgress(Math.min(rows.length, i + 200), rows.length);
      }
      cache.clear(); loaded.clear(); for (const c of subs.keys()){ await fetchColl(c); notify(c); }
      return rows.length;
    },
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();

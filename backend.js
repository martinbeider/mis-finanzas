/* Mis Finanzas — backend web.
 * Reemplaza el runtime de los artefactos de claude.ai (window.claude.use('db'), 'user', …) por Supabase,
 * con la misma API que usa la app: db.doc(path) / db.collection(path) con get, set, update, delete, add y onSnapshot.
 * - Datos personales  → tabla user_docs (cada usuario ve solo lo suyo, por RLS).
 * - Datos de mercado  → tabla market_docs (precios, velas, IPC), solo lectura; los escribe GitHub Actions.
 * Una colección que existe en las dos (ej. 'precios': mercado + 'precios/manual' personal) se ve mezclada.
 * Los cambios de otros dispositivos llegan por consulta periódica (cada 30 s con la pestaña visible).
 */
(() => {
  'use strict';
  const CFG = window.MF_CONFIG || {};
  const MARKET = new Set(['precios', 'macro', 'velas']);        // colecciones con datos compartidos de mercado
  const POLL_MS = 30000;
  window.MF_WEB = true;

  // ---------- login ----------
  let sb = null, session = null, readyResolve;
  const ready = new Promise(r => (readyResolve = r));

  const css = `
  #mfAuth{position:fixed;inset:0;z-index:100;display:flex;align-items:center;justify-content:center;padding:16px;
    background:#0b1622;background-image:radial-gradient(700px 420px at 50% 0,rgba(20,184,166,.25),transparent 70%);font:15px/1.45 "Plus Jakarta Sans",system-ui,sans-serif;color:#e8eef4}
  #mfAuth .box{width:100%;max-width:380px;background:#122233;border:1px solid rgba(255,255,255,.08);border-radius:18px;padding:26px 24px;box-shadow:0 24px 60px -20px rgba(0,0,0,.6)}
  #mfAuth h1{font:600 22px Sora,system-ui,sans-serif;margin:0 0 4px;display:flex;align-items:center;gap:10px}
  #mfAuth .logo{width:30px;height:30px;border-radius:9px;background:linear-gradient(135deg,#14b8a6,#0e7490);display:inline-flex;align-items:center;justify-content:center}
  #mfAuth p{margin:0 0 16px;color:#9fb0c0;font-size:13px}
  #mfAuth label{display:block;font-size:12px;color:#9fb0c0;margin:12px 0 4px}
  #mfAuth input{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.14);background:#0b1622;color:#e8eef4;font:inherit}
  #mfAuth input:focus{outline:2px solid #14b8a6;border-color:transparent}
  #mfAuth button.pri{width:100%;margin-top:18px;padding:11px;border:0;border-radius:10px;background:#14b8a6;color:#04211e;font:600 15px inherit;cursor:pointer}
  #mfAuth button.pri:disabled{opacity:.6}
  #mfAuth .lnk{background:none;border:0;color:#7dd3c8;font:inherit;font-size:13px;cursor:pointer;padding:0;margin-top:14px}
  #mfAuth .msg{min-height:18px;margin-top:12px;font-size:13px}
  #mfAuth .msg.err{color:#f28b82} #mfAuth .msg.ok{color:#7dd3c8}
  #mfAuth .foot{margin-top:18px;font-size:12px;color:#6f8192}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  function authEl(){ let el = document.getElementById('mfAuth'); if (!el){ el = document.createElement('div'); el.id = 'mfAuth'; document.body.appendChild(el); } return el; }
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const logo = `<span class="logo"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/></svg></span>`;

  function showAuth(mode, note){
    const el = authEl();
    const head = `<h1>${logo}Mis Finanzas</h1>`;
    if (!sb){
      el.innerHTML = `<div class="box">${head}<p>Falta configurar la conexión con la base de datos (archivo <b>config.js</b>). Seguí la guía del README.</p></div>`;
      return;
    }
    if (mode === 'newpass'){
      el.innerHTML = `<div class="box">${head}<p>${note || 'Elegí tu contraseña para entrar.'}</p>
        <form id="mfF"><label>Contraseña nueva (mínimo 8 caracteres)</label><input id="mfP1" type="password" autocomplete="new-password" required minlength="8">
        <label>Repetir contraseña</label><input id="mfP2" type="password" autocomplete="new-password" required minlength="8">
        <button class="pri" type="submit">Guardar y entrar</button><div class="msg" id="mfM"></div></form></div>`;
      el.querySelector('#mfF').onsubmit = async e => {
        e.preventDefault(); const m = el.querySelector('#mfM'), p1 = el.querySelector('#mfP1').value, p2 = el.querySelector('#mfP2').value;
        if (p1.length < 8) { m.className = 'msg err'; m.textContent = 'Mínimo 8 caracteres.'; return; }
        if (p1 !== p2) { m.className = 'msg err'; m.textContent = 'Las contraseñas no coinciden.'; return; }
        const b = e.target.querySelector('button'); b.disabled = true;
        const { error } = await sb.auth.updateUser({ password: p1 });
        b.disabled = false;
        if (error) { m.className = 'msg err'; m.textContent = error.message; return; }
        history.replaceState(null, '', location.pathname); hideAuth(); start();
      };
      return;
    }
    if (mode === 'forgot'){
      el.innerHTML = `<div class="box">${head}<p>Te mandamos un mail con un link para elegir una contraseña nueva.</p>
        <form id="mfF"><label>Tu mail</label><input id="mfE" type="email" autocomplete="email" required>
        <button class="pri" type="submit">Mandarme el link</button><div class="msg" id="mfM"></div></form>
        <button class="lnk" id="mfBack">← Volver</button></div>`;
      el.querySelector('#mfBack').onclick = () => showAuth('login');
      el.querySelector('#mfF').onsubmit = async e => {
        e.preventDefault(); const m = el.querySelector('#mfM'); const b = e.target.querySelector('button'); b.disabled = true;
        const { error } = await sb.auth.resetPasswordForEmail(el.querySelector('#mfE').value.trim(), { redirectTo: location.origin + location.pathname });
        b.disabled = false;
        m.className = 'msg ' + (error ? 'err' : 'ok'); m.textContent = error ? error.message : 'Listo: si el mail está registrado, te llega el link en unos minutos (revisá spam).';
      };
      return;
    }
    el.innerHTML = `<div class="box">${head}<p>${note ? esc(note) : 'Entrá con tu mail y contraseña.'}</p>
      <form id="mfF"><label>Mail</label><input id="mfE" type="email" autocomplete="email" required>
      <label>Contraseña</label><input id="mfP" type="password" autocomplete="current-password" required>
      <button class="pri" type="submit">Entrar</button><div class="msg" id="mfM"></div></form>
      <button class="lnk" id="mfFg">Olvidé mi contraseña</button>
      <div class="foot">Es una app por invitación. Si no tenés cuenta, pedile una invitación al administrador.</div></div>`;
    el.querySelector('#mfFg').onclick = () => showAuth('forgot');
    el.querySelector('#mfF').onsubmit = async e => {
      e.preventDefault(); const m = el.querySelector('#mfM'); const b = e.target.querySelector('button'); b.disabled = true; m.textContent = '';
      const { data, error } = await sb.auth.signInWithPassword({ email: el.querySelector('#mfE').value.trim(), password: el.querySelector('#mfP').value });
      b.disabled = false;
      if (error) { m.className = 'msg err'; m.textContent = /invalid/i.test(error.message) ? 'Mail o contraseña incorrectos.' : error.message; return; }
      session = data.session; hideAuth(); start();
    };
  }
  function hideAuth(){ const el = document.getElementById('mfAuth'); if (el) el.remove(); }

  let started = false;
  function start(){
    if (started || !session) return; started = true;
    window.MF_USER_EMAIL = session.user.email;
    readyResolve(true);
  }

  async function boot(){
    if (!window.supabase || !CFG.supabaseUrl || !CFG.supabaseAnonKey){ showAuth('login'); return; }
    sb = window.supabase.createClient(CFG.supabaseUrl, CFG.supabaseAnonKey, { auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true } });
    const h = location.hash;
    const isInvite = /type=(invite|recovery|signup)/.test(h);
    sb.auth.onAuthStateChange((ev, s) => {
      if (ev === 'PASSWORD_RECOVERY') { session = s; showAuth('newpass', 'Elegí una contraseña nueva.'); return; }
      if (ev === 'SIGNED_OUT') { location.replace(location.pathname); return; }
      if (s) session = s;
    });
    const { data } = await sb.auth.getSession();
    session = data.session;
    if (session && isInvite) { showAuth('newpass', '¡Bienvenido! Elegí una contraseña para tus próximos ingresos.'); return; }
    if (session) { if (/access_token=/.test(h)) history.replaceState(null, '', location.pathname); start(); return; }
    const err = /error_description=([^&]+)/.exec(h);
    showAuth('login', err ? decodeURIComponent(err[1].replace(/\+/g, ' ')) + '. Pedí que te reenvíen la invitación o usá "Olvidé mi contraseña".' : '');
  }

  // ---------- documento / colección con la API del runtime ----------
  const uid = () => session && session.user.id;
  const cache = new Map();     // coll -> Map(id -> {data, version, src})
  const loaded = new Set();    // colls ya traídas al menos una vez
  const subs = new Map();      // coll -> Set(fn)
  const inflight = new Map();
  const freeze = o => o;       // (los datos que entregamos no se mutan en la app)
  const splitPath = p => { const i = p.lastIndexOf('/'); return [p.slice(0, i), p.slice(i + 1)]; };
  const meta = { fromCache: false, hasPendingWrites: false };
  const err = (code, message) => ({ code, message });

  function docSnap(id, entry){
    return { id, exists: !!entry, data: () => entry ? freeze(entry.data) : undefined, metadata: meta };
  }
  function querySnap(coll){
    const m = cache.get(coll) || new Map();
    const ids = [...m.keys()].sort();
    const docs = ids.map(id => docSnap(id, m.get(id)));
    return { docs, size: docs.length, empty: !docs.length, docChanges: () => [], metadata: meta };
  }
  async function fetchColl(coll){
    if (inflight.has(coll)) return inflight.get(coll);
    const p = (async () => {
      const m = new Map();
      if (MARKET.has(coll.split('/')[0]) && !coll.includes('/')){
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
  async function refreshAll(){
    if (document.hidden) return;
    for (const coll of subs.keys()){
      try {
        const before = JSON.stringify([...(cache.get(coll) || new Map()).entries()].map(([k, v]) => [k, v.version]));
        await fetchColl(coll);
        const after = JSON.stringify([...(cache.get(coll) || new Map()).entries()].map(([k, v]) => [k, v.version]));
        if (before !== after) notify(coll);
      } catch (e) { /* reintenta en la próxima vuelta */ }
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
  const isObj = v => v && typeof v === 'object' && !Array.isArray(v);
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
    const ref = {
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
    return ref;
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

  const user = {
    id: async () => uid(), isOwner: async () => true, canEdit: async () => true, can: async () => true,
    email: () => session && session.user.email,
  };
  window.claude = {
    async use(name){
      if (name === 'db'){ await ready; return db; }
      if (name === 'user'){ await ready; return user; }
      return null;   // mcp, sample, etc. no existen fuera de claude.ai
    }
  };
  window.MF = {
    signOut: () => sb && sb.auth.signOut(),
    email: () => session && session.user.email,
    accountHtml(){
      return `<div class="sub">Entraste como <b>${esc(session && session.user.email)}</b>. Tus datos se guardan en tu cuenta y solo los ves vos.</div>
        <div class="row" style="margin-top:10px;flex-wrap:wrap;gap:8px">
          <button class="btn" id="acPass">Cambiar contraseña</button>
          <label class="btn" style="display:inline-block">Importar respaldo completo<input type="file" id="acImp" accept=".json,application/json" hidden></label>
          <button class="btn danger" id="acOut">Cerrar sesión</button><span class="hint" id="acMsg"></span></div>
        <p class="hint">“Importar respaldo completo” es para traer todo lo que tenías en la versión de claude.ai (movimientos, ajustes, alarmas, radar y precios manuales). Se puede repetir sin duplicar.</p>`;
    },
    bindAccount(toast){
      const msg = (t, ok) => { const m = document.getElementById('acMsg'); if (m){ m.textContent = t; m.style.color = ok ? 'var(--pos)' : 'var(--neg)'; } };
      const o = document.getElementById('acOut'); if (o) o.onclick = () => window.MF.signOut();
      const p = document.getElementById('acPass'); if (p) p.onclick = () => showAuth('newpass', 'Elegí tu contraseña nueva.');
      const f = document.getElementById('acImp'); if (f) f.onchange = async e => {
        const file = e.target.files[0]; if (!file) return;
        try {
          const n = await window.MF.importAll(JSON.parse(await file.text()), (a, b) => msg(`Importando… ${a}/${b}`, true));
          msg(`Listo: ${n} documentos importados.`, true); toast && toast('Respaldo importado');
        } catch (err) { msg('No se pudo importar: ' + err.message); }
        e.target.value = '';
      };
    },
    // Importa un respaldo completo (exportado de la versión de claude.ai): {docs: {"movs/x": {...}, ...}}
    async importAll(json, onProgress){
      const docs = json && json.docs; if (!isObj(docs)) throw new Error('El archivo no tiene el formato de respaldo completo.');
      // precios/manual y el historial diario viejo (precios/h-*) se guardan como propios y se ven junto con los del mercado
      const entries = Object.entries(docs).filter(([p]) => !MARKET.has(p.split('/')[0]) || p === 'precios/manual' || p.startsWith('precios/h-'));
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

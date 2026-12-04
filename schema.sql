-- Mis Finanzas — esquema de Supabase
-- Pegalo entero en Supabase → SQL Editor → New query → Run. Se puede correr más de una vez.

-- 1) Datos personales: cada documento pertenece a un usuario (movimientos, ajustes, alarmas, radar, precios manuales).
create table if not exists public.user_docs (
  owner      uuid        not null default auth.uid() references auth.users(id) on delete cascade,
  path       text        not null,             -- ej. 'movs/abc123', 'config/main', 'radar/actual'
  coll       text        not null,             -- colección = path sin el último segmento
  data       jsonb       not null default '{}'::jsonb,
  version    integer     not null default 1,
  updated_at timestamptz not null default now(),
  primary key (owner, path)
);
create index if not exists user_docs_coll on public.user_docs (owner, coll);

-- 2) Datos de mercado compartidos (precios, históricos, velas, IPC). Solo los escribe la actualización automática.
create table if not exists public.market_docs (
  path       text        primary key,          -- ej. 'precios/actual', 'precios/h-2026-12-03', 'velas/NVDA'
  coll       text        not null,
  data       jsonb       not null default '{}'::jsonb,
  version    integer     not null default 1,
  updated_at timestamptz not null default now()
);
create index if not exists market_docs_coll on public.market_docs (coll);

-- versión y fecha automáticas
create or replace function public.touch_doc() returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  if tg_op = 'UPDATE' then new.version := coalesce(old.version, 0) + 1; end if;
  new.coll := regexp_replace(new.path, '/[^/]+$', '');
  return new;
end $$;
drop trigger if exists user_docs_touch on public.user_docs;
create trigger user_docs_touch before insert or update on public.user_docs for each row execute function public.touch_doc();
drop trigger if exists market_docs_touch on public.market_docs;
create trigger market_docs_touch before insert or update on public.market_docs for each row execute function public.touch_doc();

-- 3) Seguridad (RLS): cada uno ve y cambia solo lo suyo; el mercado lo leen los usuarios con sesión.
alter table public.user_docs enable row level security;
alter table public.market_docs enable row level security;

drop policy if exists "propios: leer" on public.user_docs;
drop policy if exists "propios: crear" on public.user_docs;
drop policy if exists "propios: cambiar" on public.user_docs;
drop policy if exists "propios: borrar" on public.user_docs;
create policy "propios: leer"    on public.user_docs for select to authenticated using (owner = auth.uid());
create policy "propios: crear"   on public.user_docs for insert to authenticated with check (owner = auth.uid());
create policy "propios: cambiar" on public.user_docs for update to authenticated using (owner = auth.uid()) with check (owner = auth.uid());
create policy "propios: borrar"  on public.user_docs for delete to authenticated using (owner = auth.uid());

drop policy if exists "mercado: leer" on public.market_docs;
create policy "mercado: leer" on public.market_docs for select to authenticated using (true);
-- (sin políticas de escritura: solo la clave service_role de GitHub Actions puede escribir el mercado)

grant select, insert, update, delete on public.user_docs to authenticated;
grant select on public.market_docs to authenticated;

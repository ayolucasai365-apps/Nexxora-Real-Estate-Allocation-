-- =====================================================================
-- NEXXORA COMMON CORE | 01_core.sql
-- Run FIRST in a new Supabase project (SQL editor). Same pattern as the
-- Chambers app: profiles + branches + audit log, access enforced by RLS.
-- Core role: 'admin' or 'staff'. Branch-specific permissions live in
-- profiles.access (real estate: enter, approve, check, accounts).
-- =====================================================================
create extension if not exists pg_trgm;

create table branches (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  created_at timestamptz not null default now()
);

create table profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text,
  email text,
  role text not null default 'staff' check (role in ('admin','staff')),
  access text[] not null default '{}',
  branch_id uuid references branches(id),
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table audit_log (
  id bigserial primary key,
  user_id uuid default auth.uid(),
  action text not null,
  detail text,
  created_at timestamptz not null default now()
);

-- A profile is created automatically whenever a user is added in Supabase Auth
create or replace function handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into profiles (id, email, full_name)
  values (new.id, new.email,
          coalesce(new.raw_user_meta_data->>'full_name', split_part(new.email, '@', 1)))
  on conflict (id) do nothing;
  return new;
end $$;

create trigger on_auth_user_created after insert on auth.users
for each row execute function handle_new_user();

-- Access helpers used by every policy and function
create or replace function is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from profiles where id = auth.uid() and is_active and role = 'admin');
$$;

create or replace function has_access(a text) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from profiles
                 where id = auth.uid() and is_active and (role = 'admin' or a = any(access)));
$$;

-- Anyone who can enter, approve, check or add accounts remarks may see money figures
create or replace function can_see_money() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from profiles
                 where id = auth.uid() and is_active
                   and (role = 'admin' or access && array['enter','approve','check','accounts']));
$$;

-- Row-level security
alter table branches  enable row level security;
alter table profiles  enable row level security;
alter table audit_log enable row level security;

create policy branches_read   on branches  for select to authenticated using (true);
create policy branches_admin  on branches  for all    to authenticated using (is_admin()) with check (is_admin());
create policy profiles_read   on profiles  for select to authenticated using (true);
create policy profiles_admin  on profiles  for update to authenticated using (is_admin()) with check (is_admin());
create policy audit_insert    on audit_log for insert to authenticated with check (user_id = auth.uid());
create policy audit_read      on audit_log for select to authenticated using (is_admin());

insert into branches (name) values ('Head office');

-- AFTER you add your first user in Supabase (Authentication > Users), make them admin:
--   update profiles set role = 'admin' where email = 'you@example.com';

-- =====================================================================
-- NEXXORA REAL ESTATE | 02_real_estate_segment1.sql
-- Segment 1: payments, allocation to land and plots, balances, land files.
-- Run SECOND, after 01_core.sql.
-- The app never writes to the payment tables directly: it calls the
-- functions in section 6 (supabase.rpc), so the rules cannot be skipped.
-- =====================================================================

-- ---------- 1. Reference lists ----------
create table banks (
  id serial primary key,
  name text not null unique,
  active boolean not null default true
);

-- The company's own receiving accounts ("company bank credited")
create table company_accounts (
  id serial primary key,
  bank_id int not null references banks(id),
  account_name text,
  active boolean not null default true,
  unique (bank_id, account_name)
);

create table locations (                       -- a "land"
  id serial primary key,
  name text not null unique,
  active boolean not null default true
);

create table plots (
  id uuid primary key default gen_random_uuid(),
  location_id int not null references locations(id),
  plot_no text not null,
  unique (location_id, plot_no)
);

create table plot_prices (                     -- optional standard price, kept apart so general staff cannot see it
  plot_id uuid primary key references plots(id) on delete cascade,
  list_price numeric(14,2) not null check (list_price > 0)
);

create table payment_statuses (
  code text primary key,
  label text not null
);

create table remark_options (                  -- accounts department dropdown
  id serial primary key,
  label text not null unique,
  active boolean not null default true
);

-- ---------- 2. Clients (owners of payments) ----------
create table customers (
  id uuid primary key default gen_random_uuid(),
  full_name text not null,
  phone text,
  created_by uuid default auth.uid() references profiles(id),
  created_at timestamptz not null default now()
);
-- Two clients cannot have the exact same name: forces "Adeola H. Bello"
create unique index customers_name_uniq on customers (lower(btrim(full_name)));
create index customers_name_trgm on customers using gin (lower(full_name) gin_trgm_ops);

-- ---------- 3. Plot sales: what each client is paying for ----------
create table plot_sales (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references customers(id),
  plot_id uuid not null references plots(id),
  list_price numeric(14,2) check (list_price is null or list_price > 0),
  agreed_price numeric(14,2) not null check (agreed_price > 0),
  discount numeric(14,2) generated always as (coalesce(list_price, agreed_price) - agreed_price) stored,
  discount_note text,
  plan_months int,                             -- optional: payment plan not decided yet
  instalment_amount numeric(14,2),             -- optional
  status text not null default 'active' check (status in ('active','completed','cancelled')),
  created_by uuid default auth.uid() references profiles(id),
  created_at timestamptz not null default now()
);
-- A plot can have only one live sale (a cancelled sale frees the plot)
create unique index plot_sales_one_live on plot_sales (plot_id) where status in ('active','completed');

-- ---------- 4. Payments ----------
create sequence payment_receipt_seq;

create table payments (
  id uuid primary key default gen_random_uuid(),
  receipt_no text not null unique
    default ('RCP-' || lpad(nextval('payment_receipt_seq')::text, 6, '0')),
  paid_at timestamptz not null default now(),            -- automatic date and time
  company_account_id int not null references company_accounts(id),
  amount numeric(14,2) not null check (amount > 0),
  paid_by text not null,                                 -- name on the payment (audit only)
  customer_id uuid not null references customers(id),    -- the owner of the payment
  suggested_by text,                                     -- free text
  entered_by uuid not null references profiles(id),
  status text not null default 'outstanding' references payment_statuses(code),
  approved_by uuid references profiles(id),
  approved_at timestamptz,
  checked_by uuid references profiles(id),
  checked_at timestamptz,
  accounts_remark_id int references remark_options(id),
  remark_by uuid references profiles(id),
  remark_at timestamptz,
  locked boolean not null default false,
  check (approved_by is null or approved_by <> entered_by)   -- no self-approval
);

create table payment_allocations (
  id uuid primary key default gen_random_uuid(),
  payment_id uuid not null references payments(id) on delete cascade,
  plot_sale_id uuid not null references plot_sales(id),
  plot_id uuid not null references plots(id),
  amount numeric(14,2) not null check (amount > 0)
);
create index on payment_allocations (payment_id);
create index on payment_allocations (plot_sale_id);

create table payment_status_log (
  id bigserial primary key,
  payment_id uuid not null references payments(id) on delete cascade,
  status text not null references payment_statuses(code),
  set_by uuid references profiles(id),
  set_at timestamptz not null default now(),
  note text
);

create table payment_audit (
  id bigserial primary key,
  payment_id uuid not null,
  action text not null,                        -- recorded | approved | checked | amended | remark
  done_by uuid references profiles(id),
  done_at timestamptz not null default now(),
  reason text,
  before_data jsonb,
  after_data jsonb
);

-- ---------- 5. Locks and views ----------
create or replace function guard_locked_payment() returns trigger
language plpgsql as $$
begin
  if tg_op = 'DELETE' then
    if old.locked then raise exception 'Approved payments are locked and cannot be deleted'; end if;
    return old;
  end if;
  if old.locked
     and coalesce(current_setting('nexxora.amending', true), '') <> 'on'
     and (new.company_account_id, new.amount, new.paid_by, new.customer_id, new.paid_at)
         is distinct from (old.company_account_id, old.amount, old.paid_by, old.customer_id, old.paid_at) then
    raise exception 'Payment is locked. Use amend_payment with a reason.';
  end if;
  return new;
end $$;

create trigger payments_lock_guard before update or delete on payments
for each row execute function guard_locked_payment();

create or replace function guard_locked_allocations() returns trigger
language plpgsql security definer set search_path = public as $$
declare pid uuid := coalesce(new.payment_id, old.payment_id);
begin
  if coalesce((select locked from payments where id = pid), false)
     and coalesce(current_setting('nexxora.amending', true), '') <> 'on' then
    raise exception 'Payment is locked. Use amend_payment with a reason.';
  end if;
  return coalesce(new, old);
end $$;

create trigger allocations_lock_guard before insert or update or delete on payment_allocations
for each row execute function guard_locked_allocations();

-- The agreed price locks once any payment on that sale is approved
create or replace function guard_agreed_price() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if new.agreed_price <> old.agreed_price
     and coalesce(current_setting('nexxora.amending', true), '') <> 'on'
     and exists (select 1 from payment_allocations a join payments p on p.id = a.payment_id
                 where a.plot_sale_id = old.id and p.approved_at is not null) then
    raise exception 'Price is locked because payments are approved. Use change_agreed_price with a reason.';
  end if;
  return new;
end $$;

create trigger plot_sales_price_guard before update on plot_sales
for each row execute function guard_agreed_price();

-- Balance per plot sale: only approved payments reduce it
create view plot_sale_balances with (security_invoker = true) as
select s.id as plot_sale_id, s.customer_id, s.plot_id, s.list_price, s.agreed_price, s.discount, s.status,
       coalesce(sum(a.amount) filter (where p.approved_at is not null), 0) as paid_approved,
       coalesce(sum(a.amount) filter (where p.approved_at is null), 0)     as paid_pending,
       s.agreed_price - coalesce(sum(a.amount) filter (where p.approved_at is not null), 0) as balance
from plot_sales s
left join payment_allocations a on a.plot_sale_id = s.id
left join payments p on p.id = a.payment_id
group by s.id;

-- LAND FILE, level 1: each plot of each land with its owner and balance
create view land_plot_ledger with (security_invoker = true) as
select l.id as location_id, l.name as location, pl.id as plot_id, pl.plot_no,
       b.plot_sale_id, c.id as customer_id, c.full_name as owner,
       b.list_price, b.agreed_price, b.discount, b.paid_approved, b.paid_pending, b.balance
from plot_sale_balances b
join plots pl on pl.id = b.plot_id
join locations l on l.id = pl.location_id
join customers c on c.id = b.customer_id
where b.status <> 'cancelled';

-- LAND FILE, level 2: every payment entry that landed on each plot
create view land_payment_entries with (security_invoker = true) as
select l.id as location_id, l.name as location, pl.plot_no, a.plot_sale_id,
       c.full_name as owner, p.id as payment_id, p.receipt_no, p.paid_at, a.amount,
       bk.name || coalesce(' - ' || ca.account_name, '') as company_bank,
       p.suggested_by, p.status, (p.approved_at is not null) as approved
from payment_allocations a
join payments p on p.id = a.payment_id
join plots pl on pl.id = a.plot_id
join locations l on l.id = pl.location_id
join plot_sales s on s.id = a.plot_sale_id
join customers c on c.id = s.customer_id
join company_accounts ca on ca.id = p.company_account_id
join banks bk on bk.id = ca.bank_id;

-- ---------- 6. Functions the app calls (supabase.rpc) ----------

-- Duplicate-name check for "quick add new client"
create or replace function find_similar_customers(p_name text, p_phone text default null)
returns table (id uuid, full_name text, phone text, similarity real, live_plots bigint)
language sql stable set search_path = public, extensions as $$
  select c.id, c.full_name, c.phone,
         similarity(lower(c.full_name), lower(p_name)) as similarity,
         (select count(*) from plot_sales s where s.customer_id = c.id and s.status <> 'cancelled')
  from customers c
  where similarity(lower(c.full_name), lower(p_name)) > 0.4
     or (p_phone is not null and p_phone <> '' and c.phone = p_phone)
  order by 4 desc
  limit 10;
$$;

-- Record a payment and its allocation lines in one go.
-- p_allocations: [{"plot_sale_id": "...", "amount": 50000}, ...]
create or replace function record_payment(
  p_company_account_id int, p_amount numeric, p_paid_by text, p_customer_id uuid,
  p_suggested_by text, p_allocations jsonb)
returns uuid language plpgsql security definer set search_path = public as $$
declare pid uuid; total numeric; bad int;
begin
  if not has_access('enter') then raise exception 'Not allowed to enter payments'; end if;
  select coalesce(sum(x.amount), 0) into total
    from jsonb_to_recordset(p_allocations) as x(plot_sale_id uuid, amount numeric);
  if total <> p_amount then
    raise exception 'Allocations (%) must add up to the amount paid (%)', total, p_amount;
  end if;
  select count(*) into bad
    from jsonb_to_recordset(p_allocations) as x(plot_sale_id uuid, amount numeric)
    left join plot_sales s on s.id = x.plot_sale_id
    where s.id is null or s.customer_id <> p_customer_id or s.status = 'cancelled'
       or x.amount is null or x.amount <= 0;
  if bad > 0 then
    raise exception 'Every allocation line must be a live plot sale that belongs to the client this payment is meant for';
  end if;
  insert into payments (company_account_id, amount, paid_by, customer_id, suggested_by, entered_by)
  values (p_company_account_id, p_amount, p_paid_by, p_customer_id, nullif(btrim(p_suggested_by), ''), auth.uid())
  returning id into pid;
  insert into payment_allocations (payment_id, plot_sale_id, plot_id, amount)
  select pid, x.plot_sale_id, s.plot_id, x.amount
    from jsonb_to_recordset(p_allocations) as x(plot_sale_id uuid, amount numeric)
    join plot_sales s on s.id = x.plot_sale_id;
  insert into payment_status_log (payment_id, status, set_by) values (pid, 'outstanding', auth.uid());
  insert into payment_audit (payment_id, action, done_by) values (pid, 'recorded', auth.uid());
  return pid;
end $$;

-- Approve and lock. The person who entered the payment cannot approve it.
create or replace function approve_payment(p_payment_id uuid)
returns void language plpgsql security definer set search_path = public as $$
begin
  if not has_access('approve') then raise exception 'Not allowed to approve payments'; end if;
  if exists (select 1 from payments where id = p_payment_id and entered_by = auth.uid()) then
    raise exception 'You cannot approve a payment you entered';
  end if;
  update payments set approved_by = auth.uid(), approved_at = now(), locked = true
   where id = p_payment_id and approved_at is null;
  if not found then raise exception 'Payment not found or already approved'; end if;
  insert into payment_audit (payment_id, action, done_by) values (p_payment_id, 'approved', auth.uid());
end $$;

create or replace function check_payment(p_payment_id uuid)
returns void language plpgsql security definer set search_path = public as $$
begin
  if not has_access('check') then raise exception 'Not allowed to check payments'; end if;
  update payments set checked_by = auth.uid(), checked_at = now() where id = p_payment_id;
  insert into payment_audit (payment_id, action, done_by) values (p_payment_id, 'checked', auth.uid());
end $$;

-- Status can be posted by one or several staff; every change is logged
create or replace function set_payment_status(p_payment_id uuid, p_status text, p_note text default null)
returns void language plpgsql security definer set search_path = public as $$
begin
  if not (has_access('enter') or has_access('approve') or has_access('check') or has_access('accounts')) then
    raise exception 'Not allowed to set status';
  end if;
  update payments set status = p_status where id = p_payment_id;
  insert into payment_status_log (payment_id, status, set_by, note)
  values (p_payment_id, p_status, auth.uid(), p_note);
end $$;

create or replace function add_accounts_remark(p_payment_id uuid, p_remark_id int)
returns void language plpgsql security definer set search_path = public as $$
begin
  if not has_access('accounts') then raise exception 'Only the accounts department can add remarks'; end if;
  update payments set accounts_remark_id = p_remark_id, remark_by = auth.uid(), remark_at = now()
   where id = p_payment_id;
  insert into payment_audit (payment_id, action, done_by) values (p_payment_id, 'remark', auth.uid());
end $$;

-- Change a locked payment: a reason is compulsory and before/after is kept. Admin only.
create or replace function amend_payment(
  p_payment_id uuid, p_reason text, p_company_account_id int, p_amount numeric,
  p_paid_by text, p_customer_id uuid, p_allocations jsonb)
returns void language plpgsql security definer set search_path = public as $$
declare before_row jsonb; before_alloc jsonb; total numeric; bad int;
begin
  if not is_admin() then raise exception 'Only an admin can amend a payment'; end if;
  if p_reason is null or btrim(p_reason) = '' then raise exception 'A reason is required'; end if;
  select coalesce(sum(x.amount), 0) into total
    from jsonb_to_recordset(p_allocations) as x(plot_sale_id uuid, amount numeric);
  if total <> p_amount then
    raise exception 'Allocations (%) must add up to the amount paid (%)', total, p_amount;
  end if;
  select count(*) into bad
    from jsonb_to_recordset(p_allocations) as x(plot_sale_id uuid, amount numeric)
    left join plot_sales s on s.id = x.plot_sale_id
    where s.id is null or s.customer_id <> p_customer_id or s.status = 'cancelled'
       or x.amount is null or x.amount <= 0;
  if bad > 0 then raise exception 'Every allocation line must be a live plot sale of the client'; end if;
  select to_jsonb(p) into before_row from payments p where p.id = p_payment_id;
  select coalesce(jsonb_agg(to_jsonb(a)), '[]'::jsonb) into before_alloc
    from payment_allocations a where a.payment_id = p_payment_id;

  perform set_config('nexxora.amending', 'on', true);       -- this transaction only
  update payments set company_account_id = p_company_account_id, amount = p_amount,
                      paid_by = p_paid_by, customer_id = p_customer_id where id = p_payment_id;
  delete from payment_allocations where payment_id = p_payment_id;
  insert into payment_allocations (payment_id, plot_sale_id, plot_id, amount)
  select p_payment_id, x.plot_sale_id, s.plot_id, x.amount
    from jsonb_to_recordset(p_allocations) as x(plot_sale_id uuid, amount numeric)
    join plot_sales s on s.id = x.plot_sale_id;

  insert into payment_audit (payment_id, action, done_by, reason, before_data, after_data)
  values (p_payment_id, 'amended', auth.uid(), p_reason,
          jsonb_build_object('payment', before_row, 'allocations', before_alloc),
          jsonb_build_object('allocations', p_allocations));
end $$;

-- Change an agreed price after payments are approved: admin only, reason required
create or replace function change_agreed_price(p_plot_sale_id uuid, p_new_price numeric, p_reason text)
returns void language plpgsql security definer set search_path = public as $$
declare old_price numeric;
begin
  if not is_admin() then raise exception 'Only an admin can change a locked price'; end if;
  if p_reason is null or btrim(p_reason) = '' then raise exception 'A reason is required'; end if;
  if p_new_price is null or p_new_price <= 0 then raise exception 'Enter a price above zero'; end if;
  select agreed_price into old_price from plot_sales where id = p_plot_sale_id;
  perform set_config('nexxora.amending', 'on', true);
  update plot_sales set agreed_price = p_new_price where id = p_plot_sale_id;
  insert into audit_log (action, detail)
  values ('price_change', p_plot_sale_id::text || ': ' || old_price::text || ' -> ' || p_new_price::text || ' | ' || p_reason);
end $$;

-- ---------- 7. Row-level security ----------
alter table banks               enable row level security;
alter table company_accounts    enable row level security;
alter table locations           enable row level security;
alter table plots               enable row level security;
alter table plot_prices         enable row level security;
alter table payment_statuses    enable row level security;
alter table remark_options      enable row level security;
alter table customers           enable row level security;
alter table plot_sales          enable row level security;
alter table payments            enable row level security;
alter table payment_allocations enable row level security;
alter table payment_status_log  enable row level security;
alter table payment_audit       enable row level security;

-- Lists everyone signed in may read (dropdowns); only admins change them
create policy read_all on banks            for select to authenticated using (true);
create policy read_all on company_accounts for select to authenticated using (true);
create policy read_all on locations        for select to authenticated using (true);
create policy read_all on plots            for select to authenticated using (true);
create policy read_all on payment_statuses for select to authenticated using (true);
create policy read_all on remark_options   for select to authenticated using (true);
create policy admin_write on banks            for all to authenticated using (is_admin()) with check (is_admin());
create policy admin_write on company_accounts for all to authenticated using (is_admin()) with check (is_admin());
create policy admin_write on locations        for all to authenticated using (is_admin()) with check (is_admin());
create policy admin_write on plots            for all to authenticated using (is_admin()) with check (is_admin());
create policy admin_write on payment_statuses for all to authenticated using (is_admin()) with check (is_admin());
create policy admin_write on remark_options   for all to authenticated using (is_admin()) with check (is_admin());

-- Clients: all staff can read; staff who enter payments can add (quick add)
create policy read_all   on customers for select to authenticated using (true);
create policy quick_add  on customers for insert to authenticated with check (has_access('enter'));

-- Money tables: hidden from general staff
create policy money_read on plot_prices         for select to authenticated using (can_see_money());
create policy admin_write on plot_prices        for all    to authenticated using (is_admin()) with check (is_admin());
create policy money_read on plot_sales          for select to authenticated using (can_see_money());
create policy sale_insert on plot_sales         for insert to authenticated with check (has_access('enter'));
create policy sale_update on plot_sales         for update to authenticated using (has_access('enter')) with check (has_access('enter'));
create policy money_read on payments            for select to authenticated using (can_see_money());
create policy money_read on payment_allocations for select to authenticated using (can_see_money());
create policy money_read on payment_status_log  for select to authenticated using (can_see_money());
create policy audit_read on payment_audit       for select to authenticated
  using (has_access('approve') or has_access('check') or has_access('accounts'));
-- No insert/update/delete policies on the payment tables: only the functions above can write.

-- ---------- 8. Test data (replace later) ----------
insert into payment_statuses (code, label) values ('outstanding', 'Outstanding'), ('complete', 'Complete');

insert into banks (name) values
  ('Access Bank'), ('Citibank Nigeria'), ('Ecobank Nigeria'), ('Fidelity Bank'),
  ('First Bank of Nigeria'), ('First City Monument Bank (FCMB)'), ('Globus Bank'),
  ('Guaranty Trust Bank (GTBank)'), ('Jaiz Bank'), ('Keystone Bank'), ('Polaris Bank'),
  ('Providus Bank'), ('Stanbic IBTC Bank'), ('Standard Chartered Bank'), ('Sterling Bank'),
  ('SunTrust Bank'), ('TAJBank'), ('Titan Trust Bank'), ('Union Bank of Nigeria'),
  ('United Bank for Africa (UBA)'), ('Unity Bank'), ('Wema Bank'), ('Zenith Bank');

insert into company_accounts (bank_id, account_name)
  select id, 'Main collections (test)' from banks where name = 'Zenith Bank';
insert into company_accounts (bank_id, account_name)
  select id, 'Land sales (test)' from banks where name = 'Guaranty Trust Bank (GTBank)';

insert into locations (name) values
  ('Tanke'), ('Fate'), ('GRA'), ('Ganmo'), ('Sango'), ('Gaa-Akanbi'), ('Oke-Odo'), ('Adewole');

insert into plots (location_id, plot_no)
  select l.id, n::text from locations l, generate_series(1, 20) n;

insert into remark_options (label) values ('Verified'), ('Pending bank confirmation'), ('Query raised');  -- placeholders

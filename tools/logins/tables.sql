-- Logins of the Signal Reader Bot (Windows app). Runs once in the bot's own Supabase project (not Dragora's). Only the function `logins` can read it: no policies.
-- Safe to run more than once.
create table if not exists public.bot_users (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now(),
  username text not null,
  name text not null default '',
  password_hash text,                       -- empty only for the admin before the first login
  claim_until timestamptz,                  -- until then the first login of the admin sets the password
  role text not null default 'user' check (role in ('admin', 'user')),
  active boolean not null default true,
  session_ver integer not null default 1,   -- raised by a new password or a pause: ends every session
  device text,                              -- the one computer this login is used on (hashed)
  last_seen timestamptz,
  app_version text,
  mt5_key text,                             -- the trading account in use (hashed), so two bots never trade the same account
  mt5_seen timestamptz,
  trading text not null default '' check (trading in ('', 'DEMO', 'REAL')),   -- what the bot was doing at the last check
  open_trades integer not null default 0,
  fails integer not null default 0,
  locked_until timestamptz
);
create unique index if not exists bot_users_username on public.bot_users (lower(username));
create unique index if not exists bot_users_one_admin on public.bot_users (role) where role = 'admin';
create index if not exists bot_users_mt5 on public.bot_users (mt5_key);
alter table public.bot_users enable row level security;
revoke all on public.bot_users from anon, authenticated;

-- What the bot's own trades made or lost on each day, so the admin can help (friends are told in the message with their login).
create table if not exists public.bot_days (
  user_id uuid not null references public.bot_users (id) on delete cascade,
  account text not null,                    -- the trading account (hashed): a new demo account does not replace the old days
  day date not null,
  mode text not null check (mode in ('DEMO', 'REAL')),
  net numeric not null default 0,
  won integer not null default 0,
  lost integer not null default 0,
  made numeric not null default 0,
  gave numeric not null default 0,          -- dollars lost
  primary key (user_id, account, day)
);
create index if not exists bot_days_day on public.bot_days (day);
alter table public.bot_days enable row level security;
revoke all on public.bot_days from anon, authenticated;

-- Wrong password tries per connection, and a secret that only the function uses.
create table if not exists public.bot_tries (key text primary key, hits integer not null, window_start timestamptz not null);
create table if not exists public.bot_secret (id boolean primary key default true check (id), value text not null);
insert into public.bot_secret (value) values (gen_random_uuid()::text || gen_random_uuid()::text) on conflict do nothing;
alter table public.bot_tries enable row level security;
alter table public.bot_secret enable row level security;
revoke all on public.bot_tries, public.bot_secret from anon, authenticated;
grant select, insert, update, delete on public.bot_users, public.bot_days, public.bot_tries, public.bot_secret to service_role;

-- Counts one try and returns how many there were in this time window. One step, so tries at the same moment are all counted.
create or replace function public.bot_try(p_key text, p_minutes integer) returns integer language sql security invoker set search_path = '' as $$
  insert into public.bot_tries as t (key, hits, window_start) values (p_key, 1, now())
  on conflict (key) do update set
    hits = case when t.window_start < now() - make_interval(mins => p_minutes) then 1 else t.hits + 1 end,
    window_start = case when t.window_start < now() - make_interval(mins => p_minutes) then now() else t.window_start end
  returning hits
$$;
revoke execute on function public.bot_try(text, integer) from public, anon, authenticated;
grant execute on function public.bot_try(text, integer) to service_role;

-- ============================================================================
-- ClarifyAI Phase 8 Migration: User Notification & Privacy Preferences
-- Reuses existing public.profiles (UUID) and verified_sessions RLS model.
-- Run in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

-- ----------------------------------------------------------------------------
-- 1. User Notification & Privacy Preferences Table
-- ----------------------------------------------------------------------------
create table if not exists public.user_preferences (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  notification_preferences jsonb not null default '{}'::jsonb,
  privacy_preferences jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- ----------------------------------------------------------------------------
-- 2. Database Integrity Trigger: Mandatory Security Notifications Cannot Be
--    Disabled Even on Direct SQL / Authenticated PostgREST Writes
-- ----------------------------------------------------------------------------
create or replace function public.enforce_user_preferences_security()
returns trigger
language plpgsql
as $$
declare
  locked_sec jsonb := jsonb_build_object(
    'password_changed', true,
    'primary_email_changed', true,
    'backup_email_events', true,
    'account_recovery_activity', true,
    'suspicious_account_activity', true,
    'important_security_alerts', true
  );
begin
  if new.notification_preferences is null or jsonb_typeof(new.notification_preferences) <> 'object' then
    new.notification_preferences := '{}'::jsonb;
  end if;
  if new.privacy_preferences is null or jsonb_typeof(new.privacy_preferences) <> 'object' then
    new.privacy_preferences := '{}'::jsonb;
  end if;

  new.notification_preferences := jsonb_set(
    new.notification_preferences,
    '{mandatory_security}',
    locked_sec,
    true
  );
  new.updated_at := now();
  return new;
end;
$$;

drop trigger if exists trg_enforce_user_preferences_security on public.user_preferences;
create trigger trg_enforce_user_preferences_security
  before insert or update on public.user_preferences
  for each row
  execute function public.enforce_user_preferences_security();

-- ----------------------------------------------------------------------------
-- 3. Row Level Security: Users Read & Update Only Their Own Verified Row
-- ----------------------------------------------------------------------------
alter table public.user_preferences enable row level security;

grant all on table public.user_preferences to service_role;
revoke all on table public.user_preferences from anon, authenticated;
grant select, insert, update on table public.user_preferences to authenticated;

drop policy if exists user_preferences_verified_own_select on public.user_preferences;
create policy user_preferences_verified_own_select
  on public.user_preferences
  for select
  to authenticated
  using (
    user_id = auth.uid()
    and exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id::text = (auth.jwt() ->> 'session_id')
    )
  );

drop policy if exists user_preferences_verified_own_insert on public.user_preferences;
create policy user_preferences_verified_own_insert
  on public.user_preferences
  for insert
  to authenticated
  with check (
    user_id = auth.uid()
    and exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id::text = (auth.jwt() ->> 'session_id')
    )
  );

drop policy if exists user_preferences_verified_own_update on public.user_preferences;
create policy user_preferences_verified_own_update
  on public.user_preferences
  for update
  to authenticated
  using (
    user_id = auth.uid()
    and exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id::text = (auth.jwt() ->> 'session_id')
    )
  )
  with check (
    user_id = auth.uid()
    and exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id::text = (auth.jwt() ->> 'session_id')
    )
  );

commit;

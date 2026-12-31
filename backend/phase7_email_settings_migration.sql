-- ============================================================================
-- ClarifyAI Email Services & Account Recovery Migration
-- Supports: Primary Email Change, Private Backup Email, OTP Verification,
-- and Verified-Backup Account Recovery without duplicating user identities.
-- Run in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------
-- 1. Extend public.profiles with private backup email fields (single source of
--    truth for primary_email = profiles.email; no duplicate user email row)
-- ----------------------------------------------------------------------------
alter table public.profiles
  add column if not exists backup_email text null,
  add column if not exists backup_email_verified boolean not null default false,
  add column if not exists backup_email_verified_at timestamptz null,
  add column if not exists updated_at timestamptz not null default now();

alter table public.profiles
  drop constraint if exists profiles_backup_not_primary_check;

alter table public.profiles
  add constraint profiles_backup_not_primary_check
  check (backup_email is null or lower(backup_email) <> lower(email));

create unique index if not exists uq_profiles_email_lower
  on public.profiles (lower(email));

-- Guarantees a verified backup email uniquely maps to at most one account
create unique index if not exists uq_profiles_verified_backup_email
  on public.profiles (lower(backup_email))
  where backup_email is not null and backup_email_verified = true;

-- Re-assert strict lock on direct client writes to profiles
alter table public.profiles enable row level security;
grant all on table public.profiles to service_role;
revoke insert, update, delete, truncate on public.profiles from anon, authenticated;

-- ----------------------------------------------------------------------------
-- 2. Email Change & Account Recovery Verification Requests (Hashed OTP Only)
-- ----------------------------------------------------------------------------
create table if not exists public.email_verification_requests (
  id uuid primary key default gen_random_uuid(),
  -- Nullable only for unmatched anti-enumeration decoy recovery challenges
  user_id uuid null references public.profiles(id) on delete cascade,
  purpose text not null check (
    purpose in (
      'PRIMARY_CHANGE',
      'BACKUP_VERIFY',
      'RECOVERY_BACKUP_OTP',
      'RECOVERY_NEW_PRIMARY'
    )
  ),
  target_email text not null,
  previous_email text null,
  otp_hash text not null,
  otp_salt text not null,
  grant_token_hash text null,
  grant_expires_at timestamptz null,
  grant_consumed_at timestamptz null,
  parent_request_id uuid null references public.email_verification_requests(id) on delete set null,
  verification_status text not null default 'PENDING' check (
    verification_status in ('PENDING', 'VERIFIED', 'CONSUMED', 'EXPIRED', 'LOCKED', 'CANCELLED')
  ),
  attempts integer not null default 0 check (attempts >= 0),
  max_attempts integer not null default 5 check (max_attempts >= 1),
  resend_available_at timestamptz not null default (now() + interval '30 seconds'),
  expires_at timestamptz not null,
  verified_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint email_ver_req_user_required_check
    check (purpose = 'RECOVERY_BACKUP_OTP' or user_id is not null)
);

create index if not exists idx_email_ver_req_user_purpose_status
  on public.email_verification_requests (user_id, purpose, verification_status, created_at desc);

create index if not exists idx_email_ver_req_grant_hash
  on public.email_verification_requests (grant_token_hash)
  where grant_token_hash is not null;

create index if not exists idx_email_ver_req_pending_exp
  on public.email_verification_requests (expires_at)
  where verification_status = 'PENDING';

-- ----------------------------------------------------------------------------
-- 3. Row Level Security & Column-Restricted Read Access
--    Never expose otp_hash, otp_salt, or grant_token_hash to clients.
-- ----------------------------------------------------------------------------
alter table public.email_verification_requests enable row level security;

grant all on table public.email_verification_requests to service_role;
revoke all on table public.email_verification_requests from anon, authenticated;

grant select (
  id,
  user_id,
  purpose,
  target_email,
  previous_email,
  verification_status,
  attempts,
  max_attempts,
  resend_available_at,
  expires_at,
  verified_at,
  created_at,
  updated_at
) on table public.email_verification_requests to authenticated;

drop policy if exists email_ver_req_verified_own_select on public.email_verification_requests;
create policy email_ver_req_verified_own_select
  on public.email_verification_requests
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

commit;

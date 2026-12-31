-- ============================================================================
-- ClarifyAI Phase 9 Migration: Client Profile Enhancement & Developer Profile Updates
-- Extends existing public.profiles & public.developer_profiles without
-- creating duplicate profile tables or altering user UUIDs / roles.
-- Run in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

-- ----------------------------------------------------------------------------
-- 1. Client Profile & Shared Username Enhancements on public.profiles
-- ----------------------------------------------------------------------------
alter table public.profiles
  add column if not exists full_name text not null default '',
  add column if not exists phone_number text not null default '',
  add column if not exists residential_address text not null default '',
  add column if not exists background_occupation text not null default '',
  add column if not exists background_other_details text not null default '',
  add column if not exists instagram_url text not null default '',
  add column if not exists linkedin_url text not null default '',
  add column if not exists github_url text not null default '',
  add column if not exists portfolio_url text not null default '',
  add column if not exists youtube_url text not null default '';

alter table public.profiles
  drop constraint if exists profiles_background_occupation_check;

alter table public.profiles
  add constraint profiles_background_occupation_check
  check (
    background_occupation in (
      '',
      'Not Formally Educated',
      'Educated Background',
      'Business Background',
      'Freelancer',
      'Entrepreneur',
      'Student',
      'Teacher',
      'Other'
    )
  );

-- Enforce case-insensitive username uniqueness on existing profiles table
create unique index if not exists uq_profiles_username_lower
  on public.profiles (lower(username));

-- ----------------------------------------------------------------------------
-- 2. Developer Profile Updates (Current Company, City Name, Present Address)
-- ----------------------------------------------------------------------------
alter table public.developer_profiles
  add column if not exists current_company text not null default '',
  add column if not exists city_name text not null default '',
  add column if not exists present_address text not null default '';

-- Re-assert strict backend-only mutation controls
grant all on table public.profiles to service_role;
revoke insert, update, delete, truncate on public.profiles from anon, authenticated;

grant all on table public.developer_profiles to service_role;
revoke insert, update, delete, truncate on public.developer_profiles from anon, authenticated;

commit;

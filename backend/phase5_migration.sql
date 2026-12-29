-- ============================================================================
-- ClarifyAI Phase 5 Migration: Real AI Analysis Runs, Editable/Approved Reports,
-- Immutability Locks, RLS Policies & Document Category Extension
-- Run in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------
-- 1. Extend existing Phase 4 document category constraint cleanly
-- ----------------------------------------------------------------------------
alter table public.project_documents
  drop constraint if exists project_documents_category_check;

alter table public.project_documents
  add constraint project_documents_category_check check (
    category in (
      'GENERAL',
      'REQUIREMENT_DOC',
      'CLARIFICATION_SUPPORT',
      'CHAT_ATTACHMENT',
      'REPORT_DRAFT',
      'AI_ANALYSIS_REPORT',
      'FINAL_BRIEF'
    )
  );

-- ----------------------------------------------------------------------------
-- 2. Background AI Analysis Runs (prevents duplicate concurrent jobs per project)
-- ----------------------------------------------------------------------------
create table if not exists public.ai_analysis_runs (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  triggered_by uuid not null references public.profiles(id) on delete cascade,
  run_mode text not null check (run_mode in ('INITIAL_ANALYSIS', 'REANALYSIS', 'FINAL_BRIEF')),
  status text not null check (status in ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'TIMED_OUT', 'RATE_LIMITED')),
  provider text not null default 'gemini',
  model_name text not null default '',
  attempt_number integer not null default 1 check (attempt_number >= 1),
  retry_of_run_id uuid null references public.ai_analysis_runs(id) on delete set null,
  based_on_report_id uuid null,
  input_snapshot jsonb not null default '{}'::jsonb,
  unreadable_documents jsonb not null default '[]'::jsonb,
  error_code text null,
  error_message text not null default '',
  retry_after_seconds integer null,
  timeout_at timestamptz not null,
  started_at timestamptz null,
  completed_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create unique index if not exists uq_ai_runs_active_per_project
  on public.ai_analysis_runs (project_id)
  where status in ('QUEUED', 'RUNNING');

create index if not exists idx_ai_runs_project_created
  on public.ai_analysis_runs (project_id, created_at desc);

-- ----------------------------------------------------------------------------
-- 3. AI Analysis Reports & Final Brief Draft/Approved Snapshots
-- ----------------------------------------------------------------------------
create table if not exists public.ai_analysis_reports (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  run_id uuid not null unique references public.ai_analysis_runs(id) on delete cascade,
  version_number integer not null check (version_number >= 1),
  report_kind text not null check (report_kind in ('AI_ANALYSIS_REPORT', 'FINAL_BRIEF')),
  status text not null default 'DRAFT_REVIEW' check (status in ('DRAFT_REVIEW', 'APPROVED', 'SENT')),
  visibility_scope text not null default 'DEVELOPER_ONLY' check (visibility_scope in ('DEVELOPER_ONLY', 'SHARED')),
  title text not null,
  summary text not null default '',
  structured_content jsonb not null default '{}'::jsonb,
  suggested_questions jsonb not null default '[]'::jsonb,
  unreadable_documents jsonb not null default '[]'::jsonb,
  pdf_document_id uuid null references public.project_documents(id) on delete set null,
  brief_version_id uuid null references public.project_brief_versions(id) on delete set null,
  sent_message_id uuid null references public.project_messages(id) on delete set null,
  created_by uuid not null references public.profiles(id) on delete cascade,
  edited_by uuid null references public.profiles(id) on delete set null,
  edited_at timestamptz null,
  approved_by uuid null references public.profiles(id) on delete set null,
  approved_at timestamptz null,
  sent_by uuid null references public.profiles(id) on delete set null,
  sent_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (project_id, report_kind, version_number)
);

create index if not exists idx_ai_reports_project_version
  on public.ai_analysis_reports (project_id, version_number desc);

alter table public.project_brief_versions
  add column if not exists source_run_id uuid null references public.ai_analysis_runs(id) on delete set null;

alter table public.clarifications
  add column if not exists ai_source_report_id uuid null references public.ai_analysis_reports(id) on delete set null;

-- Lock content & PDF link of approved reports while still permitting SENT/SHARED advancement
create or replace function public.prevent_approved_ai_report_edit()
returns trigger
language plpgsql
as $$
begin
  if old.approved_at is not null then
    if new.title is distinct from old.title
      or new.summary is distinct from old.summary
      or new.structured_content is distinct from old.structured_content
      or new.suggested_questions is distinct from old.suggested_questions
      or new.pdf_document_id is distinct from old.pdf_document_id
    then
      raise exception 'Approved AI reports are locked and cannot be modified.';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_prevent_approved_ai_report_edit on public.ai_analysis_reports;
create trigger trg_prevent_approved_ai_report_edit
  before update on public.ai_analysis_reports
  for each row
  execute function public.prevent_approved_ai_report_edit();

-- ----------------------------------------------------------------------------
-- 4. Row Level Security, Verified Session Checks & Direct Write Locks
-- ----------------------------------------------------------------------------
alter table public.ai_analysis_runs enable row level security;
alter table public.ai_analysis_reports enable row level security;

grant all on table public.ai_analysis_runs to service_role;
grant all on table public.ai_analysis_reports to service_role;

revoke insert, update, delete, truncate on public.ai_analysis_runs from anon, authenticated;
revoke insert, update, delete, truncate on public.ai_analysis_reports from anon, authenticated;

grant select on table public.ai_analysis_runs to authenticated;
grant select on table public.ai_analysis_reports to authenticated;

drop policy if exists ai_runs_accepted_dev_select on public.ai_analysis_runs;
create policy ai_runs_accepted_dev_select
  on public.ai_analysis_runs
  for select
  to authenticated
  using (
    exists (
      select 1 from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and exists (
      select 1 from public.projects p
      join public.project_members pm on pm.project_id = p.id
      where p.id = ai_analysis_runs.project_id
        and p.status <> 'DRAFT'
        and pm.developer_id = auth.uid()
    )
  );

drop policy if exists ai_reports_verified_participant_select on public.ai_analysis_reports;
create policy ai_reports_verified_participant_select
  on public.ai_analysis_reports
  for select
  to authenticated
  using (
    exists (
      select 1 from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and exists (
      select 1 from public.projects p
      where p.id = ai_analysis_reports.project_id
        and p.status <> 'DRAFT'
        and (
          exists (
            select 1 from public.project_members pm
            where pm.project_id = p.id and pm.developer_id = auth.uid()
          )
          or (
            p.client_id = auth.uid()
            and ai_analysis_reports.visibility_scope = 'SHARED'
            and ai_analysis_reports.approved_at is not null
            and ai_analysis_reports.status = 'SENT'
          )
        )
    )
  );

commit;

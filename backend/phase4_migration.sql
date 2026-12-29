-- ============================================================================
-- ClarifyAI Phase 4 Migration: Shared Workspace, Private Project Documents,
-- Clarifications, Project Chat, Notifications & Brief Version Infrastructure
-- Also grants missing service_role / authenticated table permissions for Phase 3.
-- Run in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------
-- 0. Ensure Phase 3 Tables Have Backend service_role & RLS Select Privileges
-- ----------------------------------------------------------------------------
grant all on table public.projects to service_role;
grant all on table public.project_invitations to service_role;
grant all on table public.project_members to service_role;
grant all on table public.project_status_history to service_role;

grant select on table public.projects to authenticated;
grant select on table public.project_invitations to authenticated;
grant select on table public.project_members to authenticated;
grant select on table public.project_status_history to authenticated;

-- ----------------------------------------------------------------------------
-- 1. Phase 4 Tables
-- ----------------------------------------------------------------------------

create table if not exists public.project_documents (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  uploaded_by uuid not null references public.profiles(id) on delete cascade,
  uploader_role text not null check (uploader_role in ('client', 'developer')),
  category text not null default 'GENERAL' check (
    category in (
      'GENERAL',
      'REQUIREMENT_DOC',
      'CLARIFICATION_SUPPORT',
      'CHAT_ATTACHMENT',
      'REPORT_DRAFT',
      'FINAL_BRIEF'
    )
  ),
  visibility_scope text not null default 'SHARED' check (
    visibility_scope in ('SHARED', 'DEVELOPER_ONLY')
  ),
  file_name text not null,
  storage_path text not null unique,
  mime_type text not null,
  file_size bigint not null check (file_size > 0 and file_size <= 10485760),
  description text not null default '',
  created_at timestamptz not null default now()
);

create index if not exists idx_project_documents_project_created
  on public.project_documents (project_id, created_at desc);

create table if not exists public.clarifications (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  created_by uuid not null references public.profiles(id) on delete cascade,
  question_text text not null,
  context_note text not null default '',
  source_type text not null default 'MANUAL' check (
    source_type in ('MANUAL', 'AI_SUGGESTED_EDITED')
  ),
  status text not null default 'OPEN' check (
    status in ('OPEN', 'ANSWERED', 'RESOLVED')
  ),
  follow_up_of uuid null references public.clarifications(id) on delete set null,
  resolved_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_clarifications_project_created
  on public.clarifications (project_id, created_at desc);

create table if not exists public.clarification_answers (
  id uuid primary key default gen_random_uuid(),
  clarification_id uuid not null references public.clarifications(id) on delete cascade,
  project_id uuid not null references public.projects(id) on delete cascade,
  answered_by uuid not null references public.profiles(id) on delete cascade,
  answer_text text not null,
  document_id uuid null references public.project_documents(id) on delete set null,
  created_at timestamptz not null default now()
);

create index if not exists idx_clarification_answers_clarification_created
  on public.clarification_answers (clarification_id, created_at asc);

create table if not exists public.project_messages (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  sender_id uuid not null references public.profiles(id) on delete cascade,
  message_type text not null default 'TEXT' check (
    message_type in ('TEXT', 'ATTACHMENT', 'AI_REPORT', 'FINAL_BRIEF')
  ),
  body text not null default '',
  attachment_document_id uuid null references public.project_documents(id) on delete set null,
  summary_highlights jsonb null,
  report_version integer null,
  created_at timestamptz not null default now()
);

create index if not exists idx_project_messages_project_created
  on public.project_messages (project_id, created_at asc);

create table if not exists public.project_briefs (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null unique references public.projects(id) on delete cascade,
  current_version integer not null default 0,
  latest_version_id uuid null,
  status text not null default 'PENDING' check (
    status in ('PENDING', 'PUBLISHED', 'CONFIRMED', 'CHANGES_REQUESTED')
  ),
  confirmed_by uuid null references public.profiles(id) on delete set null,
  confirmed_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Versioned snapshots: earlier final briefs & AI reports are NEVER overwritten
create table if not exists public.project_brief_versions (
  id uuid primary key default gen_random_uuid(),
  brief_id uuid not null references public.project_briefs(id) on delete cascade,
  project_id uuid not null references public.projects(id) on delete cascade,
  version_number integer not null check (version_number >= 1),
  kind text not null default 'FINAL_BRIEF' check (
    kind in ('AI_ANALYSIS_REPORT', 'FINAL_BRIEF')
  ),
  visibility_scope text not null default 'SHARED' check (
    visibility_scope in ('DEVELOPER_ONLY', 'SHARED')
  ),
  title text not null,
  summary text not null default '',
  structured_content jsonb not null default '{}'::jsonb,
  document_id uuid null references public.project_documents(id) on delete set null,
  created_by uuid not null references public.profiles(id) on delete cascade,
  approved_by uuid null references public.profiles(id) on delete set null,
  approved_at timestamptz null,
  client_confirmed_by uuid null references public.profiles(id) on delete set null,
  client_confirmed_at timestamptz null,
  client_change_note text not null default '',
  created_at timestamptz not null default now(),
  unique (brief_id, version_number)
);

create index if not exists idx_project_brief_versions_project_ver
  on public.project_brief_versions (project_id, version_number desc);

create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  project_id uuid null references public.projects(id) on delete cascade,
  event_type text not null,
  title text not null,
  body text not null default '',
  target_tab text not null default 'overview',
  is_read boolean not null default false,
  read_at timestamptz null,
  created_at timestamptz not null default now()
);

create index if not exists idx_notifications_user_read_created
  on public.notifications (user_id, is_read, created_at desc);

-- Protect published brief/report version snapshots from content overwrite
create or replace function public.prevent_brief_version_overwrite()
returns trigger
language plpgsql
as $$
begin
  if old.approved_at is not null then
    if new.version_number is distinct from old.version_number
      or new.kind is distinct from old.kind
      or new.title is distinct from old.title
      or new.summary is distinct from old.summary
      or new.structured_content is distinct from old.structured_content
      or new.document_id is distinct from old.document_id
    then
      raise exception 'Published project brief versions are immutable; create a new version instead.';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_prevent_brief_version_overwrite on public.project_brief_versions;
create trigger trg_prevent_brief_version_overwrite
  before update on public.project_brief_versions
  for each row
  execute function public.prevent_brief_version_overwrite();

-- ----------------------------------------------------------------------------
-- 2. Private Supabase Storage Bucket for Project Documents & PDFs
-- ----------------------------------------------------------------------------
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'project-files',
  'project-files',
  false,
  10485760,
  array[
    'application/pdf',
    'text/plain',
    'text/markdown',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'image/png',
    'image/jpeg',
    'image/webp'
  ]
)
on conflict (id) do update
set
  public = false,
  file_size_limit = 10485760,
  allowed_mime_types = excluded.allowed_mime_types;

-- ----------------------------------------------------------------------------
-- 3. Row Level Security, Verified Session Checks & Direct-Write Locks
-- ----------------------------------------------------------------------------

alter table public.project_documents enable row level security;
alter table public.clarifications enable row level security;
alter table public.clarification_answers enable row level security;
alter table public.project_messages enable row level security;
alter table public.project_briefs enable row level security;
alter table public.project_brief_versions enable row level security;
alter table public.notifications enable row level security;

grant all on table public.project_documents to service_role;
grant all on table public.clarifications to service_role;
grant all on table public.clarification_answers to service_role;
grant all on table public.project_messages to service_role;
grant all on table public.project_briefs to service_role;
grant all on table public.project_brief_versions to service_role;
grant all on table public.notifications to service_role;

revoke insert, update, delete, truncate on public.project_documents from anon, authenticated;
revoke insert, update, delete, truncate on public.clarifications from anon, authenticated;
revoke insert, update, delete, truncate on public.clarification_answers from anon, authenticated;
revoke insert, update, delete, truncate on public.project_messages from anon, authenticated;
revoke insert, update, delete, truncate on public.project_briefs from anon, authenticated;
revoke insert, update, delete, truncate on public.project_brief_versions from anon, authenticated;
revoke insert, update, delete, truncate on public.notifications from anon, authenticated;

grant select on table public.project_documents to authenticated;
grant select on table public.clarifications to authenticated;
grant select on table public.clarification_answers to authenticated;
grant select on table public.project_messages to authenticated;
grant select on table public.project_briefs to authenticated;
grant select on table public.project_brief_versions to authenticated;
grant select on table public.notifications to authenticated;

drop policy if exists project_documents_verified_select on public.project_documents;
create policy project_documents_verified_select
  on public.project_documents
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
      where p.id = project_documents.project_id
        and (
          (p.client_id = auth.uid() and project_documents.visibility_scope = 'SHARED')
          or (
            p.status <> 'DRAFT'
            and exists (
              select 1 from public.project_members pm
              where pm.project_id = p.id and pm.developer_id = auth.uid()
            )
          )
        )
    )
  );

drop policy if exists clarifications_verified_select on public.clarifications;
create policy clarifications_verified_select
  on public.clarifications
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
      where p.id = clarifications.project_id
        and p.status <> 'DRAFT'
        and (
          p.client_id = auth.uid()
          or exists (
            select 1 from public.project_members pm
            where pm.project_id = p.id and pm.developer_id = auth.uid()
          )
        )
    )
  );

drop policy if exists clarification_answers_verified_select on public.clarification_answers;
create policy clarification_answers_verified_select
  on public.clarification_answers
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
      where p.id = clarification_answers.project_id
        and p.status <> 'DRAFT'
        and (
          p.client_id = auth.uid()
          or exists (
            select 1 from public.project_members pm
            where pm.project_id = p.id and pm.developer_id = auth.uid()
          )
        )
    )
  );

drop policy if exists project_messages_verified_select on public.project_messages;
create policy project_messages_verified_select
  on public.project_messages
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
      where p.id = project_messages.project_id
        and p.status <> 'DRAFT'
        and (
          p.client_id = auth.uid()
          or exists (
            select 1 from public.project_members pm
            where pm.project_id = p.id and pm.developer_id = auth.uid()
          )
        )
    )
  );

drop policy if exists project_briefs_verified_select on public.project_briefs;
create policy project_briefs_verified_select
  on public.project_briefs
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
      where p.id = project_briefs.project_id
        and p.status <> 'DRAFT'
        and (
          p.client_id = auth.uid()
          or exists (
            select 1 from public.project_members pm
            where pm.project_id = p.id and pm.developer_id = auth.uid()
          )
        )
    )
  );

drop policy if exists project_brief_versions_verified_select on public.project_brief_versions;
create policy project_brief_versions_verified_select
  on public.project_brief_versions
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
      where p.id = project_brief_versions.project_id
        and p.status <> 'DRAFT'
        and (
          (
            p.client_id = auth.uid()
            and project_brief_versions.visibility_scope = 'SHARED'
            and project_brief_versions.approved_at is not null
          )
          or exists (
            select 1 from public.project_members pm
            where pm.project_id = p.id and pm.developer_id = auth.uid()
          )
        )
    )
  );

drop policy if exists notifications_verified_own_select on public.notifications;
create policy notifications_verified_own_select
  on public.notifications
  for select
  to authenticated
  using (
    exists (
      select 1 from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and user_id = auth.uid()
  );

commit;

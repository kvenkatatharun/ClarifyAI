-- ============================================================================
-- ClarifyAI Phase 3 Migration: Client Projects, Invitations, Members,
-- Completion Workflow, Status History & Atomic RPCs
-- Run in Supabase SQL Editor. Safe to wrap cleanly in begin; ... commit;.
-- ============================================================================

begin;

create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------
-- 1. Tables
-- ----------------------------------------------------------------------------

create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  client_id uuid not null references public.profiles(id) on delete cascade,
  title text not null,
  description text not null,
  category text not null default '',
  objectives text not null default '',
  expected_features text not null default '',
  target_audience text not null default '',
  optional_technologies text[] not null default '{}',
  optional_budget text not null default '',
  expected_completion_date date null,
  status text not null check (status in ('DRAFT', 'ACTIVE', 'COMPLETED', 'CANCELLED')),
  completion_requested_by uuid null references public.profiles(id) on delete set null,
  completion_requested_at timestamptz null,
  completion_request_note text not null default '',
  completed_by uuid null references public.profiles(id) on delete set null,
  completed_at timestamptz null,
  cancelled_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_projects_client_status_updated
  on public.projects (client_id, status, updated_at desc);

create table if not exists public.project_invitations (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  client_id uuid not null references public.profiles(id) on delete cascade,
  developer_id uuid not null references public.profiles(id) on delete cascade,
  invitation_message text not null default '',
  status text not null check (status in ('PENDING', 'ACCEPTED', 'DECLINED', 'EXPIRED')),
  expires_at timestamptz not null default (now() + interval '7 days'),
  responded_at timestamptz null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Prevent duplicate PENDING invitations for the same project and developer
create unique index if not exists uq_project_invitations_pending
  on public.project_invitations (project_id, developer_id)
  where status = 'PENDING';

create index if not exists idx_project_invitations_dev_status_created
  on public.project_invitations (developer_id, status, created_at desc);

create index if not exists idx_project_invitations_client_status_created
  on public.project_invitations (client_id, status, created_at desc);

create index if not exists idx_project_invitations_project_status
  on public.project_invitations (project_id, status);

create table if not exists public.project_members (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null unique references public.projects(id) on delete cascade,
  client_id uuid not null references public.profiles(id) on delete cascade,
  developer_id uuid not null references public.profiles(id) on delete cascade,
  invitation_id uuid null references public.project_invitations(id) on delete set null,
  joined_at timestamptz not null default now()
);

create index if not exists idx_project_members_dev_joined
  on public.project_members (developer_id, joined_at desc);

create index if not exists idx_project_members_client
  on public.project_members (client_id);

create table if not exists public.project_status_history (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  previous_status text null,
  new_status text not null,
  event_type text not null,
  actor_id uuid null references public.profiles(id) on delete set null,
  requested_by uuid null references public.profiles(id) on delete set null,
  approved_by uuid null references public.profiles(id) on delete set null,
  note text not null default '',
  created_at timestamptz not null default now()
);

create index if not exists idx_project_status_history_project_created
  on public.project_status_history (project_id, created_at desc);

-- ----------------------------------------------------------------------------
-- 2. Row Level Security & Direct-Write Locks
-- ----------------------------------------------------------------------------

alter table public.projects enable row level security;
alter table public.project_invitations enable row level security;
alter table public.project_members enable row level security;
alter table public.project_status_history enable row level security;

-- Lock all direct table mutations from anon / authenticated clients;
-- all writes happen strictly through the Flask backend (service_role).
grant all on table public.projects to service_role;
grant all on table public.project_invitations to service_role;
grant all on table public.project_members to service_role;
grant all on table public.project_status_history to service_role;

revoke insert, update, delete, truncate on public.projects from anon, authenticated;
revoke insert, update, delete, truncate on public.project_invitations from anon, authenticated;
revoke insert, update, delete, truncate on public.project_members from anon, authenticated;
revoke insert, update, delete, truncate on public.project_status_history from anon, authenticated;

grant select on table public.projects to authenticated;
grant select on table public.project_invitations to authenticated;
grant select on table public.project_members to authenticated;
grant select on table public.project_status_history to authenticated;

drop policy if exists projects_verified_participant_select on public.projects;
create policy projects_verified_participant_select
  on public.projects
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and (
      client_id = auth.uid()
      or (
        status <> 'DRAFT'
        and exists (
          select 1
          from public.project_members pm
          where pm.project_id = projects.id
            and pm.developer_id = auth.uid()
        )
      )
    )
  );

drop policy if exists invitations_verified_participant_select on public.project_invitations;
create policy invitations_verified_participant_select
  on public.project_invitations
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and (client_id = auth.uid() or developer_id = auth.uid())
  );

drop policy if exists project_members_verified_participant_select on public.project_members;
create policy project_members_verified_participant_select
  on public.project_members
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and (client_id = auth.uid() or developer_id = auth.uid())
  );

drop policy if exists project_history_verified_participant_select on public.project_status_history;
create policy project_history_verified_participant_select
  on public.project_status_history
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.verified_sessions vs
      where vs.user_id = auth.uid()
        and vs.session_id = (auth.jwt() ->> 'session_id')
    )
    and exists (
      select 1
      from public.projects p
      where p.id = project_status_history.project_id
        and (
          p.client_id = auth.uid()
          or (
            p.status <> 'DRAFT'
            and exists (
              select 1
              from public.project_members pm
              where pm.project_id = p.id
                and pm.developer_id = auth.uid()
            )
          )
        )
    )
  );

-- ----------------------------------------------------------------------------
-- 3. Atomic RPC Functions (Backend service_role only)
-- ----------------------------------------------------------------------------

create or replace function public.create_client_project(
  p_client_id uuid,
  p_title text,
  p_description text,
  p_category text,
  p_objectives text,
  p_expected_features text,
  p_target_audience text,
  p_optional_technologies text[],
  p_optional_budget text,
  p_expected_completion_date date,
  p_status text
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_role text;
  v_proj public.projects%rowtype;
begin
  select role into v_role from public.profiles where id = p_client_id;
  if v_role is distinct from 'client' then
    return jsonb_build_object('ok', false, 'code', 'FORBIDDEN', 'error', 'Only client accounts can create projects.');
  end if;

  if p_status not in ('DRAFT', 'ACTIVE') then
    return jsonb_build_object('ok', false, 'code', 'INVALID_STATUS', 'error', 'Initial project status must be DRAFT or ACTIVE.');
  end if;

  insert into public.projects (
    client_id,
    title,
    description,
    category,
    objectives,
    expected_features,
    target_audience,
    optional_technologies,
    optional_budget,
    expected_completion_date,
    status
  ) values (
    p_client_id,
    p_title,
    p_description,
    coalesce(p_category, ''),
    coalesce(p_objectives, ''),
    coalesce(p_expected_features, ''),
    coalesce(p_target_audience, ''),
    coalesce(p_optional_technologies, '{}'::text[]),
    coalesce(p_optional_budget, ''),
    p_expected_completion_date,
    p_status
  )
  returning * into v_proj;

  insert into public.project_status_history (
    project_id,
    previous_status,
    new_status,
    event_type,
    actor_id,
    note
  ) values (
    v_proj.id,
    null,
    v_proj.status,
    case when v_proj.status = 'DRAFT' then 'PROJECT_DRAFT_SAVED' else 'PROJECT_CREATED' end,
    p_client_id,
    case when v_proj.status = 'DRAFT' then 'Saved initial project draft.' else 'Published active project request.' end
  );

  return jsonb_build_object('ok', true, 'project', to_jsonb(v_proj));
end;
$$;

create or replace function public.update_client_project(
  p_project_id uuid,
  p_client_id uuid,
  p_title text,
  p_description text,
  p_category text,
  p_objectives text,
  p_expected_features text,
  p_target_audience text,
  p_optional_technologies text[],
  p_optional_budget text,
  p_expected_completion_date date,
  p_new_status text
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_proj public.projects%rowtype;
  v_updated public.projects%rowtype;
  v_target_status text;
begin
  select * into v_proj
  from public.projects
  where id = p_project_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Project not found.');
  end if;

  if v_proj.client_id <> p_client_id then
    return jsonb_build_object('ok', false, 'code', 'FORBIDDEN', 'error', 'You do not have permission to edit this project.');
  end if;

  if v_proj.status in ('COMPLETED', 'CANCELLED') then
    return jsonb_build_object('ok', false, 'code', 'LOCKED_STATUS', 'error', 'Completed or cancelled projects cannot be edited.');
  end if;

  v_target_status := coalesce(nullif(p_new_status, ''), v_proj.status);
  if v_target_status not in ('DRAFT', 'ACTIVE') then
    return jsonb_build_object('ok', false, 'code', 'INVALID_STATUS', 'error', 'Project status can only be DRAFT or ACTIVE here.');
  end if;

  if v_proj.status = 'ACTIVE' and v_target_status = 'DRAFT' then
    return jsonb_build_object('ok', false, 'code', 'INVALID_TRANSITION', 'error', 'An ACTIVE project cannot revert to DRAFT.');
  end if;

  update public.projects
  set
    title = coalesce(p_title, title),
    description = coalesce(p_description, description),
    category = coalesce(p_category, category),
    objectives = coalesce(p_objectives, objectives),
    expected_features = coalesce(p_expected_features, expected_features),
    target_audience = coalesce(p_target_audience, target_audience),
    optional_technologies = coalesce(p_optional_technologies, optional_technologies),
    optional_budget = coalesce(p_optional_budget, optional_budget),
    expected_completion_date = p_expected_completion_date,
    status = v_target_status,
    updated_at = now()
  where id = p_project_id
  returning * into v_updated;

  if v_proj.status = 'DRAFT' and v_target_status = 'ACTIVE' then
    insert into public.project_status_history (
      project_id, previous_status, new_status, event_type, actor_id, note
    ) values (
      v_updated.id, v_proj.status, v_updated.status, 'PROJECT_ACTIVATED', p_client_id,
      'Published draft project as ACTIVE.'
    );
  else
    insert into public.project_status_history (
      project_id, previous_status, new_status, event_type, actor_id, note
    ) values (
      v_updated.id, v_proj.status, v_updated.status, 'PROJECT_UPDATED', p_client_id,
      'Updated project details.'
    );
  end if;

  return jsonb_build_object('ok', true, 'project', to_jsonb(v_updated));
end;
$$;

-- Revised lock-safe atomic invitation acceptance:
-- 1. Read invitation.project_id WITHOUT lock
-- 2. Lock projects row FOR UPDATE
-- 3. Lock project_invitations row FOR UPDATE
-- 4. Validate ownership, expiry, active status, and single member constraint
create or replace function public.accept_project_invitation(
  p_invitation_id uuid,
  p_developer_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_project_id uuid;
  v_proj public.projects%rowtype;
  v_inv public.project_invitations%rowtype;
  v_expired_count integer := 0;
  v_now timestamptz := now();
begin
  -- Step 1: read invitation's project_id without locking
  select project_id
  into v_project_id
  from public.project_invitations
  where id = p_invitation_id;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Invitation not found.');
  end if;

  -- Step 2: lock project row first
  select *
  into v_proj
  from public.projects
  where id = v_project_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Project not found.');
  end if;

  -- Step 3: lock invitation row second
  select *
  into v_inv
  from public.project_invitations
  where id = p_invitation_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Invitation not found.');
  end if;

  -- Step 4: validations
  if v_inv.developer_id <> p_developer_id then
    return jsonb_build_object('ok', false, 'code', 'FORBIDDEN', 'error', 'Only the invited developer can accept this invitation.');
  end if;

  if v_inv.status <> 'PENDING' then
    return jsonb_build_object('ok', false, 'code', 'NOT_PENDING', 'error', format('This invitation is already %s.', v_inv.status));
  end if;

  if v_inv.expires_at <= v_now then
    update public.project_invitations
    set status = 'EXPIRED', updated_at = v_now
    where id = v_inv.id and status = 'PENDING';

    return jsonb_build_object('ok', false, 'code', 'EXPIRED', 'error', 'This invitation expired after 7 days.');
  end if;

  if v_proj.status <> 'ACTIVE' then
    return jsonb_build_object('ok', false, 'code', 'PROJECT_NOT_ACTIVE', 'error', 'Invitations can only be accepted for ACTIVE projects.');
  end if;

  if exists (select 1 from public.project_members pm where pm.project_id = v_proj.id) then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_ASSIGNED', 'error', 'Another developer has already accepted this project.');
  end if;

  -- Step 5: single-member assignment + accept + expire competing pending invitations
  insert into public.project_members (
    project_id,
    client_id,
    developer_id,
    invitation_id,
    joined_at
  ) values (
    v_proj.id,
    v_proj.client_id,
    p_developer_id,
    v_inv.id,
    v_now
  );

  update public.project_invitations
  set
    status = 'ACCEPTED',
    responded_at = v_now,
    updated_at = v_now
  where id = v_inv.id;

  update public.project_invitations
  set
    status = 'EXPIRED',
    updated_at = v_now
  where project_id = v_proj.id
    and id <> v_inv.id
    and status = 'PENDING';
  get diagnostics v_expired_count = row_count;

  update public.projects
  set updated_at = v_now
  where id = v_proj.id;

  insert into public.project_status_history (
    project_id, previous_status, new_status, event_type, actor_id, approved_by, note
  ) values (
    v_proj.id,
    v_proj.status,
    v_proj.status,
    'DEVELOPER_ASSIGNED',
    p_developer_id,
    p_developer_id,
    case
      when v_expired_count > 0 then format('Developer accepted invitation; expired %s other pending invitation(s).', v_expired_count)
      else 'Developer accepted invitation and joined the project.'
    end
  );

  return jsonb_build_object(
    'ok', true,
    'invitation_id', v_inv.id,
    'project_id', v_proj.id,
    'client_id', v_proj.client_id,
    'project_title', v_proj.title,
    'expired_others', v_expired_count
  );
exception
  when unique_violation then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_ASSIGNED', 'error', 'Another developer has already accepted this project.');
end;
$$;

create or replace function public.cancel_client_project(
  p_project_id uuid,
  p_client_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_proj public.projects%rowtype;
  v_updated public.projects%rowtype;
  v_expired_count integer := 0;
  v_now timestamptz := now();
begin
  select * into v_proj
  from public.projects
  where id = p_project_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Project not found.');
  end if;

  if v_proj.client_id <> p_client_id then
    return jsonb_build_object('ok', false, 'code', 'FORBIDDEN', 'error', 'Only the project owner can cancel this project.');
  end if;

  if v_proj.status = 'CANCELLED' then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_CANCELLED', 'error', 'This project is already cancelled.');
  end if;

  if v_proj.status = 'COMPLETED' then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_COMPLETED', 'error', 'Completed projects cannot be cancelled.');
  end if;

  update public.projects
  set
    status = 'CANCELLED',
    cancelled_at = v_now,
    updated_at = v_now
  where id = p_project_id
    and status in ('DRAFT', 'ACTIVE')
  returning * into v_updated;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'CONFLICT', 'error', 'Project status changed concurrently.');
  end if;

  update public.project_invitations
  set
    status = 'EXPIRED',
    updated_at = v_now
  where project_id = p_project_id
    and status = 'PENDING';
  get diagnostics v_expired_count = row_count;

  insert into public.project_status_history (
    project_id, previous_status, new_status, event_type, actor_id, note
  ) values (
    p_project_id,
    v_proj.status,
    'CANCELLED',
    'PROJECT_CANCELLED',
    p_client_id,
    case
      when v_expired_count > 0 then format('Client cancelled project and expired %s pending invitation(s).', v_expired_count)
      else 'Client cancelled project.'
    end
  );

  return jsonb_build_object(
    'ok', true,
    'project', to_jsonb(v_updated),
    'expired_invitations', v_expired_count
  );
end;
$$;

create or replace function public.request_project_completion(
  p_project_id uuid,
  p_developer_id uuid,
  p_note text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_proj public.projects%rowtype;
  v_updated public.projects%rowtype;
  v_now timestamptz := now();
begin
  select * into v_proj
  from public.projects
  where id = p_project_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Project not found.');
  end if;

  if not exists (
    select 1 from public.project_members pm
    where pm.project_id = p_project_id
      and pm.developer_id = p_developer_id
  ) then
    return jsonb_build_object('ok', false, 'code', 'FORBIDDEN', 'error', 'Only the accepted developer on this project can request completion.');
  end if;

  if v_proj.status <> 'ACTIVE' then
    return jsonb_build_object('ok', false, 'code', 'NOT_ACTIVE', 'error', 'Only ACTIVE projects can be marked ready for completion.');
  end if;

  if v_proj.completion_requested_at is not null then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_REQUESTED', 'error', 'Completion has already been requested for this project.');
  end if;

  update public.projects
  set
    completion_requested_by = p_developer_id,
    completion_requested_at = v_now,
    completion_request_note = coalesce(p_note, ''),
    updated_at = v_now
  where id = p_project_id
    and status = 'ACTIVE'
    and completion_requested_at is null
  returning * into v_updated;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_REQUESTED', 'error', 'Completion request was already submitted.');
  end if;

  insert into public.project_status_history (
    project_id, previous_status, new_status, event_type, actor_id, requested_by, note
  ) values (
    p_project_id,
    v_proj.status,
    v_proj.status,
    'COMPLETION_REQUESTED',
    p_developer_id,
    p_developer_id,
    coalesce(nullif(trim(p_note), ''), 'Developer requested client completion approval.')
  );

  return jsonb_build_object('ok', true, 'project', to_jsonb(v_updated));
end;
$$;

create or replace function public.approve_project_completion(
  p_project_id uuid,
  p_client_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_proj public.projects%rowtype;
  v_updated public.projects%rowtype;
  v_now timestamptz := now();
begin
  select * into v_proj
  from public.projects
  where id = p_project_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Project not found.');
  end if;

  if v_proj.client_id <> p_client_id then
    return jsonb_build_object('ok', false, 'code', 'FORBIDDEN', 'error', 'Only the project owner can approve completion.');
  end if;

  if v_proj.status = 'COMPLETED' then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_COMPLETED', 'error', 'Project is already completed.');
  end if;

  if v_proj.status <> 'ACTIVE' then
    return jsonb_build_object('ok', false, 'code', 'NOT_ACTIVE', 'error', 'Only ACTIVE projects can be completed.');
  end if;

  if v_proj.completion_requested_at is null then
    return jsonb_build_object('ok', false, 'code', 'NO_COMPLETION_REQUEST', 'error', 'Completion can only be approved after the assigned developer requests completion.');
  end if;

  update public.projects
  set
    status = 'COMPLETED',
    completed_by = p_client_id,
    completed_at = v_now,
    updated_at = v_now
  where id = p_project_id
    and status = 'ACTIVE'
    and completion_requested_at is not null
  returning * into v_updated;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'CONFLICT', 'error', 'Project could not be completed due to a concurrent update.');
  end if;

  insert into public.project_status_history (
    project_id, previous_status, new_status, event_type, actor_id, requested_by, approved_by, note
  ) values (
    p_project_id,
    'ACTIVE',
    'COMPLETED',
    'PROJECT_COMPLETED',
    p_client_id,
    v_proj.completion_requested_by,
    p_client_id,
    'Client approved developer completion request.'
  );

  return jsonb_build_object('ok', true, 'project', to_jsonb(v_updated));
end;
$$;

revoke all on function public.create_client_project(uuid, text, text, text, text, text, text, text[], text, date, text) from public, anon, authenticated;
revoke all on function public.update_client_project(uuid, uuid, text, text, text, text, text, text, text[], text, date, text) from public, anon, authenticated;
revoke all on function public.accept_project_invitation(uuid, uuid) from public, anon, authenticated;
revoke all on function public.cancel_client_project(uuid, uuid) from public, anon, authenticated;
revoke all on function public.request_project_completion(uuid, uuid, text) from public, anon, authenticated;
revoke all on function public.approve_project_completion(uuid, uuid) from public, anon, authenticated;

grant execute on function public.create_client_project(uuid, text, text, text, text, text, text, text[], text, date, text) to service_role;
grant execute on function public.update_client_project(uuid, uuid, text, text, text, text, text, text, text[], text, date, text) to service_role;
grant execute on function public.accept_project_invitation(uuid, uuid) to service_role;
grant execute on function public.cancel_client_project(uuid, uuid) to service_role;
grant execute on function public.request_project_completion(uuid, uuid, text) to service_role;
grant execute on function public.approve_project_completion(uuid, uuid) to service_role;

commit;

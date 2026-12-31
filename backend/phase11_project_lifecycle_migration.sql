-- ============================================================================
-- ClarifyAI Phase 11 Migration: Developer Project Lifecycle Management,
-- Live Deployment URLs, Cancellation Reasons & Additive Indexes
-- Zero data loss: strictly additive columns, indexes, and service_role RPCs.
-- Run safely in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

-- ----------------------------------------------------------------------------
-- 1. Extend public.projects with developer start, deployment URL, & cancellation metadata
-- ----------------------------------------------------------------------------
alter table public.projects
  add column if not exists developer_started_at timestamptz null,
  add column if not exists developer_started_by uuid null references public.profiles(id) on delete set null,
  add column if not exists deployment_url text not null default '',
  add column if not exists developer_completion_summary text not null default '',
  add column if not exists cancellation_reason text not null default '',
  add column if not exists cancelled_by uuid null references public.profiles(id) on delete set null;

create index if not exists idx_projects_status_dev_started
  on public.projects (status, developer_started_at);

-- ----------------------------------------------------------------------------
-- 2. Atomic Lock-Safe Developer Project Lifecycle RPC (backend service_role only)
--    Actions:
--      - ACTIVE: marks developer work officially started (once per project; blocks retries)
--      - COMPLETED: records deployment URL, completion summary, & timestamp
--      - CANCELLED: records mandatory cancellation reason & expires pending invites
-- ----------------------------------------------------------------------------
create or replace function public.developer_update_project_lifecycle(
  p_project_id uuid,
  p_developer_id uuid,
  p_action text,
  p_deployment_url text default '',
  p_completion_summary text default '',
  p_cancellation_reason text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_proj public.projects%rowtype;
  v_updated public.projects%rowtype;
  v_action text := upper(trim(coalesce(p_action, '')));
  v_url text := trim(coalesce(p_deployment_url, ''));
  v_summary text := trim(coalesce(p_completion_summary, ''));
  v_reason text := trim(coalesce(p_cancellation_reason, ''));
  v_now timestamptz := now();
  v_expired_count integer := 0;
begin
  if v_action not in ('ACTIVE', 'COMPLETED', 'CANCELLED') then
    return jsonb_build_object('ok', false, 'code', 'INVALID_ACTION', 'error', 'Action must be ACTIVE, COMPLETED, or CANCELLED.');
  end if;

  select * into v_proj
  from public.projects
  where id = p_project_id
  for update;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'NOT_FOUND', 'error', 'Project not found.');
  end if;

  if not exists (
    select 1
    from public.project_members pm
    where pm.project_id = p_project_id
      and pm.developer_id = p_developer_id
  ) then
    return jsonb_build_object(
      'ok', false,
      'code', 'FORBIDDEN',
      'error', 'Only the assigned developer can update this project''s lifecycle status.'
    );
  end if;

  if v_proj.status = 'DRAFT' then
    return jsonb_build_object('ok', false, 'code', 'INVALID_STATUS', 'error', 'Draft projects cannot be updated here.');
  end if;

  if v_action = 'ACTIVE' then
    if v_proj.status = 'COMPLETED' then
      return jsonb_build_object('ok', false, 'code', 'ALREADY_COMPLETED', 'error', 'Completed projects cannot be moved back to Active.');
    end if;
    if v_proj.status = 'CANCELLED' then
      return jsonb_build_object('ok', false, 'code', 'ALREADY_CANCELLED', 'error', 'Cancelled projects cannot be moved back to Active.');
    end if;
    if v_proj.developer_started_at is not null then
      return jsonb_build_object(
        'ok', false,
        'code', 'ALREADY_STARTED',
        'error', 'This project is already marked Active and started.'
      );
    end if;

    update public.projects
    set
      developer_started_at = v_now,
      developer_started_by = p_developer_id,
      updated_at = v_now
    where id = p_project_id
      and status = 'ACTIVE'
      and developer_started_at is null
    returning * into v_updated;

    if not found then
      return jsonb_build_object('ok', false, 'code', 'CONFLICT', 'error', 'Project status updated concurrently.');
    end if;

    insert into public.project_status_history (
      project_id, previous_status, new_status, event_type, actor_id, note
    ) values (
      p_project_id,
      v_proj.status,
      'ACTIVE',
      'PROJECT_WORK_STARTED',
      p_developer_id,
      'Developer officially marked project Active and started working.'
    );

    return jsonb_build_object('ok', true, 'project', to_jsonb(v_updated));
  end if;

  if v_action = 'COMPLETED' then
    if v_proj.status = 'COMPLETED' then
      return jsonb_build_object('ok', false, 'code', 'ALREADY_COMPLETED', 'error', 'Project is already marked Completed.');
    end if;
    if v_proj.status = 'CANCELLED' then
      return jsonb_build_object('ok', false, 'code', 'ALREADY_CANCELLED', 'error', 'Cancelled projects cannot be marked Completed.');
    end if;
    if v_url = '' or v_summary = '' then
      return jsonb_build_object(
        'ok', false,
        'code', 'VALIDATION_ERROR',
        'error', 'Completion summary and valid live deployment URL are required.'
      );
    end if;

    update public.projects
    set
      status = 'COMPLETED',
      completed_by = p_developer_id,
      completed_at = v_now,
      deployment_url = v_url,
      developer_completion_summary = v_summary,
      developer_started_at = coalesce(v_proj.developer_started_at, v_now),
      developer_started_by = coalesce(v_proj.developer_started_by, p_developer_id),
      updated_at = v_now
    where id = p_project_id
      and status = 'ACTIVE'
    returning * into v_updated;

    if not found then
      return jsonb_build_object('ok', false, 'code', 'CONFLICT', 'error', 'Project could not be completed due to a concurrent update.');
    end if;

    insert into public.project_status_history (
      project_id, previous_status, new_status, event_type, actor_id, approved_by, note
    ) values (
      p_project_id,
      'ACTIVE',
      'COMPLETED',
      'PROJECT_COMPLETED',
      p_developer_id,
      p_developer_id,
      format('Developer completed project. Live deployment: %s', v_url)
    );

    return jsonb_build_object('ok', true, 'project', to_jsonb(v_updated));
  end if;

  -- CANCELLED action
  if v_proj.status = 'CANCELLED' then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_CANCELLED', 'error', 'This project is already Cancelled.');
  end if;
  if v_proj.status = 'COMPLETED' then
    return jsonb_build_object('ok', false, 'code', 'ALREADY_COMPLETED', 'error', 'Completed projects cannot be Cancelled.');
  end if;
  if v_reason = '' then
    return jsonb_build_object('ok', false, 'code', 'VALIDATION_ERROR', 'error', 'Cancellation reason is required.');
  end if;

  update public.projects
  set
    status = 'CANCELLED',
    cancelled_at = v_now,
    cancelled_by = p_developer_id,
    cancellation_reason = v_reason,
    updated_at = v_now
  where id = p_project_id
    and status = 'ACTIVE'
  returning * into v_updated;

  if not found then
    return jsonb_build_object('ok', false, 'code', 'CONFLICT', 'error', 'Project could not be cancelled due to a concurrent update.');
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
    'ACTIVE',
    'CANCELLED',
    'PROJECT_CANCELLED',
    p_developer_id,
    format('Developer cancelled project. Reason: %s', v_reason)
  );

  return jsonb_build_object(
    'ok', true,
    'project', to_jsonb(v_updated),
    'expired_invitations', v_expired_count
  );
end;
$$;

revoke all on function public.developer_update_project_lifecycle(uuid, uuid, text, text, text, text) from public, anon, authenticated;
grant execute on function public.developer_update_project_lifecycle(uuid, uuid, text, text, text, text) to service_role;

commit;

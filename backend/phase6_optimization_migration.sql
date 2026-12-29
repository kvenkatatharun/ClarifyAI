-- ============================================================================
-- ClarifyAI Full System Optimization Migration (Phase 6 Audit)
-- Targeted indexes matching verified query patterns across Phases 1-5.
-- Zero table rewrites, zero record deletions, zero weakened security rules.
-- Run in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

-- Speeds up Find Developers role lookup & recent developer listings
create index if not exists idx_profiles_role_created
  on public.profiles (role, created_at desc);

-- Speeds up Find Developers directory filtering ONLY on listed developers
create index if not exists idx_developer_profiles_listed_updated
  on public.developer_profiles (updated_at desc)
  where is_listed = true;

-- Speeds up backend 7-day invitation TTL enforcement & overdue sweeps
create index if not exists idx_project_invitations_pending_expiry
  on public.project_invitations (expires_at)
  where status = 'PENDING';

-- Speeds up per-project document queries scoped by visibility (SHARED vs DEVELOPER_ONLY)
create index if not exists idx_project_documents_project_vis_created
  on public.project_documents (project_id, visibility_scope, created_at desc);

-- Speeds up clarification thread lists and status filtering
create index if not exists idx_clarifications_project_status_created
  on public.clarifications (project_id, status, created_at desc);

-- Speeds up ordered chat pagination & AI context assembly
create index if not exists idx_project_messages_project_created_desc
  on public.project_messages (project_id, created_at desc);

-- Speeds up latest approved brief version lookups
create index if not exists idx_project_brief_versions_brief_ver_desc
  on public.project_brief_versions (brief_id, version_number desc);

commit;

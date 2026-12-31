-- ============================================================================
-- ClarifyAI Final Production Optimization Migration (Phase 10 Audit)
-- Additive-only PostgreSQL indexes matching verified live query patterns.
-- ZERO data loss: no deletes, no truncates, no table resets, no RLS weakening.
-- Run safely in Supabase SQL Editor. Wrapped cleanly in begin; ... commit;.
-- ============================================================================

begin;

-- Speeds up every verified_session check across middleware & RLS policies
create index if not exists idx_verified_sessions_user_session
  on public.verified_sessions (user_id, session_id);

-- Speeds up workspace clarification answer loading & AI context assembly by project
create index if not exists idx_clarification_answers_project_created
  on public.clarification_answers (project_id, created_at asc);

-- Speeds up stale background AI run sweep on active status polls
create index if not exists idx_ai_runs_active_timeout
  on public.ai_analysis_runs (timeout_at)
  where status in ('QUEUED', 'RUNNING');

-- Speeds up ordered AI report history loading per project
create index if not exists idx_ai_reports_project_created
  on public.ai_analysis_reports (project_id, created_at desc);

-- Speeds up unfiltered chronological notification feeds per user
create index if not exists idx_notifications_user_created
  on public.notifications (user_id, created_at desc);

-- Speeds up Find Developers child-table bundle lookups & profile loading
create index if not exists idx_developer_languages_dev
  on public.developer_languages (developer_id);

create index if not exists idx_developer_frameworks_dev
  on public.developer_frameworks (developer_id);

create index if not exists idx_developer_skills_dev
  on public.developer_skills (developer_id);

create index if not exists idx_developer_experience_dev_order
  on public.developer_experience (developer_id, sort_order);

create index if not exists idx_developer_portfolio_links_dev
  on public.developer_portfolio_links (developer_id);

commit;

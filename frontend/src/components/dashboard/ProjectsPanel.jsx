import { useCallback, useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Clock3,
  Edit3,
  FolderKanban,
  FolderPlus,
  History,
  Info,
  Loader2,
  Plus,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
  Users,
  X,
  XCircle,
} from 'lucide-react'
import { SparkleEffect } from '../SparkleEffect'
import { ApiError, authApi } from '../../services/api'
import { useSparkleBursts } from '../../shared/useSparkleBursts'
import './ProjectsPanels.css'

const PROJECT_CATEGORIES = [
  'Web Application',
  'Mobile Application',
  'AI & Automation',
  'SaaS Platform',
  'API & Backend',
  'E-Commerce',
  'Internal Tooling',
  'Data & Analytics',
  'Other',
]

function formatIst(iso) {
  if (!iso) return '—'
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(iso))
  } catch {
    return iso
  }
}

function StatusPill({ status }) {
  const normalized = (status || 'ACTIVE').toUpperCase()
  return (
    <span className={`proj-status-pill proj-status-pill--${normalized.toLowerCase()}`}>
      {normalized}
    </span>
  )
}

function TechTagInput({ id, items, onChange }) {
  const [draft, setDraft] = useState('')

  const addItem = () => {
    const cleaned = draft.trim()
    if (!cleaned) return
    if (!items.some((t) => t.toLowerCase() === cleaned.toLowerCase())) {
      onChange([...items, cleaned])
    }
    setDraft('')
  }

  return (
    <div className="dev-field">
      <label htmlFor={id} className="dev-label">
        Optional Technologies
      </label>
      <div className="dev-tag-input-row">
        <input
          id={id}
          type="text"
          className="dev-input"
          placeholder="e.g. React, Python, PostgreSQL"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ',') {
              e.preventDefault()
              addItem()
            }
          }}
        />
        <button type="button" className="dev-tag-add-btn" onClick={addItem}>
          <Plus size={14} aria-hidden="true" />
          <span>Add</span>
        </button>
      </div>
      {items.length > 0 && (
        <div className="dev-chip-list">
          {items.map((tag) => (
            <span key={tag} className="dev-chip">
              <span>{tag}</span>
              <button
                type="button"
                aria-label={`Remove ${tag}`}
                onClick={() => onChange(items.filter((i) => i !== tag))}
              >
                <X size={12} aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

function emptyProjectForm() {
  return {
    title: '',
    category: 'Web Application',
    description: '',
    objectives: '',
    expected_features: '',
    target_audience: '',
    optional_technologies: [],
    optional_budget: '',
    expected_completion_date: '',
  }
}

export function ProjectsPanel({
  mode = 'list',
  role = 'client',
  accessToken,
  onProjectsChanged,
  onOpenFindDevelopers,
  onOpenWorkspace,
}) {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()
  const isClient = role === 'client'

  // Create form state
  const [form, setForm] = useState(emptyProjectForm)
  const [initialDocFile, setInitialDocFile] = useState(null)
  const [submittingMode, setSubmittingMode] = useState('')
  const [formError, setFormError] = useState('')
  const [formSuccess, setFormSuccess] = useState('')

  // List state
  const [projects, setProjects] = useState([])
  const [loading, setLoading] = useState(mode === 'list')
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [listError, setListError] = useState('')
  const [listNotice, setListNotice] = useState('')
  const [q, setQ] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [sortBy, setSortBy] = useState('updated_desc')

  // Detail / Edit / Actions modal state
  const [selectedProj, setSelectedProj] = useState(null)
  const [editingProj, setEditingProj] = useState(false)
  const [editForm, setEditForm] = useState(emptyProjectForm)
  const [editStatus, setEditStatus] = useState('ACTIVE')
  const [actionBusy, setActionBusy] = useState('')
  const [confirmCancel, setConfirmCancel] = useState(false)
  const [completionNote, setCompletionNote] = useState('')

  const loadProjects = useCallback(
    (params = {}) => {
      if (mode !== 'list') return
      setLoading(true)
      setListError('')
      authApi
        .listProjects(accessToken, params)
        .then((res) => {
          setProjects(res.projects || [])
          setSchemaMissing(res.schema_ready === false)
          setLoading(false)
        })
        .catch((err) => {
          if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
            setSchemaMissing(true)
          }
          setListError(err?.message || 'Unable to load projects.')
          setLoading(false)
        })
    },
    [accessToken, mode],
  )

  useEffect(() => {
    if (mode !== 'list') return undefined
    const timer = window.setTimeout(() => {
      loadProjects({
        q,
        status: statusFilter,
        category: categoryFilter,
        sort: sortBy,
      })
    }, 160)
    return () => window.clearTimeout(timer)
  }, [mode, q, statusFilter, categoryFilter, sortBy, loadProjects])

  const handleCreateSubmit = async (targetStatus, event) => {
    if (submittingMode) return
    if (targetStatus === 'ACTIVE' && event) {
      triggerBurst(event)
    }
    setFormError('')
    setFormSuccess('')
    setSubmittingMode(targetStatus)

    try {
      const res = await authApi.createProject(accessToken, {
        ...form,
        status: targetStatus,
      })
      const createdId = res.project?.id
      let docNote = ''
      if (createdId && initialDocFile) {
        try {
          await authApi.uploadProjectDocument(
            accessToken,
            createdId,
            initialDocFile,
            'REQUIREMENT_DOC',
            'Initial supporting document uploaded with project',
          )
          docNote = ' Supporting document uploaded privately.'
        } catch (docErr) {
          docNote = ` (Project saved, but document upload failed: ${docErr?.message || 'error'})`
        }
      }
      setForm(emptyProjectForm())
      setInitialDocFile(null)
      setFormSuccess(
        `${res.message || (targetStatus === 'DRAFT' ? 'Project draft saved privately.' : 'Project created as ACTIVE.')}${docNote}`,
      )
      onProjectsChanged?.()
    } catch (err) {
      setFormError(err?.message || 'Unable to save project.')
    } finally {
      setSubmittingMode('')
    }
  }

  const openDetailModal = (proj) => {
    setSelectedProj(proj)
    setEditingProj(false)
    setConfirmCancel(false)
    setCompletionNote('')
    setListError('')
    setListNotice('')
    setEditForm({
      title: proj.title || '',
      category: proj.category || 'Web Application',
      description: proj.description || '',
      objectives: proj.objectives || '',
      expected_features: proj.expected_features || '',
      target_audience: proj.target_audience || '',
      optional_technologies: proj.optional_technologies || [],
      optional_budget: proj.optional_budget || '',
      expected_completion_date: proj.expected_completion_date || '',
    })
    setEditStatus(proj.status || 'ACTIVE')
  }

  const syncUpdatedProject = (updated) => {
    setSelectedProj(updated)
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
    onProjectsChanged?.()
  }

  const handleSaveEdit = async (e) => {
    e.preventDefault()
    if (!selectedProj || actionBusy) return
    setActionBusy('save')
    setListError('')
    setListNotice('')
    try {
      const res = await authApi.updateProject(accessToken, selectedProj.id, {
        ...editForm,
        status: editStatus,
      })
      syncUpdatedProject(res.project)
      setEditingProj(false)
      setListNotice(res.message || 'Project updated.')
    } catch (err) {
      setListError(err?.message || 'Unable to update project.')
    } finally {
      setActionBusy('')
    }
  }

  const handleCancelProject = async () => {
    if (!selectedProj || actionBusy) return
    setActionBusy('cancel')
    setListError('')
    setListNotice('')
    try {
      const res = await authApi.cancelProject(accessToken, selectedProj.id)
      syncUpdatedProject(res.project)
      setConfirmCancel(false)
      setListNotice(res.message || 'Project cancelled.')
    } catch (err) {
      setListError(err?.message || 'Unable to cancel project.')
    } finally {
      setActionBusy('')
    }
  }

  const handleRequestCompletion = async () => {
    if (!selectedProj || actionBusy) return
    setActionBusy('request_completion')
    setListError('')
    setListNotice('')
    try {
      const res = await authApi.requestProjectCompletion(accessToken, selectedProj.id, {
        note: completionNote,
      })
      syncUpdatedProject(res.project)
      setListNotice(res.message || 'Completion requested.')
    } catch (err) {
      setListError(err?.message || 'Unable to request completion.')
    } finally {
      setActionBusy('')
    }
  }

  const handleApproveCompletion = async () => {
    if (!selectedProj || actionBusy) return
    setActionBusy('approve_completion')
    setListError('')
    setListNotice('')
    try {
      const res = await authApi.approveProjectCompletion(accessToken, selectedProj.id)
      syncUpdatedProject(res.project)
      setListNotice(res.message || 'Project marked COMPLETED.')
    } catch (err) {
      setListError(err?.message || 'Unable to approve completion.')
    } finally {
      setActionBusy('')
    }
  }

  if (mode === 'create' && isClient) {
    return (
      <motion.section
        className="dash-panel proj-wrap"
        initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
        animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        aria-labelledby="new-project-heading"
      >
        <div className="dash-panel__head">
          <div className="dash-panel__title-group">
            <span className="dash-panel__icon" aria-hidden="true">
              <FolderPlus size={20} />
            </span>
            <div>
              <h2 id="new-project-heading" className="dash-panel__title">
                New Project Request
              </h2>
              <p className="dash-panel__subtitle">
                Save a private Draft or publish an Active project so listed developers can be invited.
              </p>
            </div>
          </div>
          <span className="dash-role-pill">DRAFT / ACTIVE</span>
        </div>

        <div className="proj-ai-notice" role="note">
          <Info size={18} aria-hidden="true" />
          <div>
            <strong>External AI Processing Notice:</strong> Your submitted project description and
            future supporting documents will be processed by an external AI service once a developer
            runs AI requirement analysis (Phase 5). Avoid pasting passwords or sensitive secrets here.
          </div>
        </div>

        {formError && (
          <div className="auth-alert auth-alert--error" role="alert">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{formError}</span>
          </div>
        )}

        {formSuccess && (
          <div className="auth-alert auth-alert--success" role="status">
            <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{formSuccess}</span>
          </div>
        )}

        <form className="dev-form" onSubmit={(e) => e.preventDefault()}>
          <div className="dev-two-col">
            <div className="dev-field">
              <label htmlFor="proj-title" className="dev-label">
                Project Name *
              </label>
              <input
                id="proj-title"
                type="text"
                className="dev-input"
                placeholder="e.g. Client Requirement Portal"
                value={form.title}
                onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
                maxLength={120}
              />
            </div>

            <div className="dev-field">
              <label htmlFor="proj-category" className="dev-label">
                Category *
              </label>
              <select
                id="proj-category"
                className="dev-input"
                value={form.category}
                onChange={(e) => setForm((f) => ({ ...f, category: e.target.value }))}
              >
                {PROJECT_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="dev-field">
            <label htmlFor="proj-desc" className="dev-label">
              Project Description *
            </label>
            <textarea
              id="proj-desc"
              rows={4}
              className="dev-input dev-textarea"
              placeholder="Explain what you want to build, the problem it solves, and any key constraints..."
              value={form.description}
              onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              maxLength={5000}
            />
          </div>

          <div className="dev-two-col">
            <div className="dev-field">
              <label htmlFor="proj-obj" className="dev-label">
                Objectives {submittingMode !== 'DRAFT' ? '(required to publish Active)' : ''}
              </label>
              <textarea
                id="proj-obj"
                rows={3}
                className="dev-input dev-textarea"
                placeholder="Main business or technical goals..."
                value={form.objectives}
                onChange={(e) => setForm((f) => ({ ...f, objectives: e.target.value }))}
                maxLength={3000}
              />
            </div>

            <div className="dev-field">
              <label htmlFor="proj-features" className="dev-label">
                Expected Features {submittingMode !== 'DRAFT' ? '(required to publish Active)' : ''}
              </label>
              <textarea
                id="proj-features"
                rows={3}
                className="dev-input dev-textarea"
                placeholder="Core pages, workflows, or capabilities..."
                value={form.expected_features}
                onChange={(e) => setForm((f) => ({ ...f, expected_features: e.target.value }))}
                maxLength={4000}
              />
            </div>
          </div>

          <div className="dev-two-col">
            <div className="dev-field">
              <label htmlFor="proj-audience" className="dev-label">
                Target Audience
              </label>
              <input
                id="proj-audience"
                type="text"
                className="dev-input"
                placeholder="Who will use this application?"
                value={form.target_audience}
                onChange={(e) => setForm((f) => ({ ...f, target_audience: e.target.value }))}
                maxLength={1000}
              />
            </div>

            <TechTagInput
              id="proj-tech-input"
              items={form.optional_technologies}
              onChange={(tags) => setForm((f) => ({ ...f, optional_technologies: tags }))}
            />
          </div>

          <div className="dev-two-col">
            <div className="dev-field">
              <label htmlFor="proj-budget" className="dev-label">
                Optional Budget
              </label>
              <input
                id="proj-budget"
                type="text"
                className="dev-input"
                placeholder="e.g. Flexible, or estimated range"
                value={form.optional_budget}
                onChange={(e) => setForm((f) => ({ ...f, optional_budget: e.target.value }))}
                maxLength={80}
              />
            </div>

            <div className="dev-field">
              <label htmlFor="proj-date" className="dev-label">
                Expected Completion Date
              </label>
              <input
                id="proj-date"
                type="date"
                className="dev-input"
                value={form.expected_completion_date}
                onChange={(e) =>
                  setForm((f) => ({ ...f, expected_completion_date: e.target.value }))
                }
              />
            </div>
          </div>

          <div className="ws-doc-upload-card">
            <label htmlFor="proj-init-doc" className="dev-label">
              Optional Supporting Document (Private Storage — PDF, DOCX, TXT, MD, PNG, JPG, WebP,
              max 10 MB)
            </label>
            <input
              id="proj-init-doc"
              type="file"
              className="dev-input"
              accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp"
              onChange={(e) => setInitialDocFile(e.target.files?.[0] || null)}
              disabled={Boolean(submittingMode)}
            />
          </div>

          <div className="proj-form-actions">
            <button
              type="button"
              className="btn-bubble btn-bubble--outline"
              disabled={Boolean(submittingMode)}
              onClick={() => handleCreateSubmit('DRAFT')}
            >
              {submittingMode === 'DRAFT' ? (
                <>
                  <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                  <span>Saving Draft...</span>
                </>
              ) : (
                <span>Save as Draft</span>
              )}
            </button>

            <button
              type="button"
              className="btn-bubble btn-bubble--navy btn-sparkle-host"
              disabled={Boolean(submittingMode)}
              onClick={(e) => handleCreateSubmit('ACTIVE', e)}
            >
              <SparkleEffect bursts={bursts} />
              {submittingMode === 'ACTIVE' ? (
                <>
                  <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                  <span>Creating Project...</span>
                </>
              ) : (
                <>
                  <Sparkles size={16} aria-hidden="true" />
                  <span>Create Project</span>
                </>
              )}
            </button>
          </div>
        </form>
      </motion.section>
    )
  }

  return (
    <motion.section
      className="dash-panel proj-wrap"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="my-projects-heading"
    >
      <div className="dash-panel__head">
        <div className="dash-panel__title-group">
          <span className="dash-panel__icon" aria-hidden="true">
            <FolderKanban size={20} />
          </span>
          <div>
            <h2 id="my-projects-heading" className="dash-panel__title">
              My Projects
            </h2>
            <p className="dash-panel__subtitle">
              {isClient
                ? 'Manage Draft and Active requests, invite listed developers, and approve completions.'
                : 'Accepted projects you collaborate on. Request completion once requirements are fulfilled.'}
            </p>
          </div>
        </div>
        <span className="dash-role-pill">{projects.length} Visible</span>
      </div>

      <div className="proj-filter-grid">
        <div className="dev-search-box">
          <Search size={16} aria-hidden="true" />
          <input
            type="search"
            className="dev-search-input"
            placeholder="Search projects..."
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label="Search projects"
          />
        </div>

        <select
          className="dev-input dev-select-sm"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by status"
        >
          <option value="">All Statuses</option>
          {isClient && <option value="DRAFT">DRAFT</option>}
          <option value="ACTIVE">ACTIVE</option>
          <option value="COMPLETED">COMPLETED</option>
          <option value="CANCELLED">CANCELLED</option>
        </select>

        <select
          className="dev-input dev-select-sm"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          aria-label="Filter by category"
        >
          <option value="">All Categories</option>
          {PROJECT_CATEGORIES.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </select>

        <select
          className="dev-input dev-select-sm"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          aria-label="Sort projects"
        >
          <option value="updated_desc">Updated (Newest)</option>
          <option value="updated_asc">Updated (Oldest)</option>
          <option value="created_desc">Created (Newest)</option>
          <option value="title_asc">Title (A–Z)</option>
        </select>
      </div>

      {listError && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{listError}</span>
        </div>
      )}

      {listNotice && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{listNotice}</span>
        </div>
      )}

      {schemaMissing ? (
        <div className="dash-empty-box">
          <ShieldCheck size={24} aria-hidden="true" />
          <strong>Phase 3 Database Migration Required</strong>
          <p>
            Run the Phase 3 SQL migration in Supabase SQL Editor, then refresh to manage projects
            and invitations.
          </p>
        </div>
      ) : loading ? (
        <div className="dash-loading-card" role="status" aria-live="polite">
          <Loader2 size={22} className="spin-icon" aria-hidden="true" />
          <span>Loading your projects from ClarifyAI...</span>
        </div>
      ) : projects.length === 0 ? (
        <div className="dash-empty-box">
          <FolderKanban size={26} aria-hidden="true" />
          <strong>No projects yet</strong>
          <p>
            {isClient
              ? 'Create a project draft or publish an active request from New Project.'
              : 'Accept an invitation from Incoming Invitations to see your projects here.'}
          </p>
        </div>
      ) : (
        <div className="proj-cards-grid">
          {projects.map((proj) => (
            <motion.article
              key={proj.id}
              className="proj-card"
              whileHover={shouldReduceMotion ? undefined : { y: -3 }}
              transition={{ duration: 0.2 }}
            >
              <div className="proj-card__top">
                <div>
                  <h3 className="proj-card__title">{proj.title}</h3>
                  <span className="proj-card__category">{proj.category || 'General'}</span>
                </div>
                <StatusPill status={proj.status} />
              </div>

              <p className="proj-card__desc">{proj.description}</p>

              {proj.completion_requested && proj.status === 'ACTIVE' && (
                <div className="proj-completion-flag">
                  <Clock3 size={14} aria-hidden="true" />
                  <span>
                    {isClient
                      ? 'Developer requested completion approval'
                      : 'Completion approval pending client review'}
                  </span>
                </div>
              )}

              <div className="proj-meta-list">
                <div className="proj-meta-item">
                  <span>{isClient ? 'Assigned Developer' : 'Client'}</span>
                  <strong>
                    {isClient
                      ? proj.assigned_developer?.username || 'Unassigned'
                      : proj.client?.username || 'Client'}
                  </strong>
                </div>
                <div className="proj-meta-item">
                  <span>{isClient ? 'Created' : 'Joined'}</span>
                  <strong>
                    {formatIst(isClient ? proj.created_at : proj.assigned_developer?.joined_at || proj.created_at)}
                  </strong>
                </div>
                <div className="proj-meta-item">
                  <span>Updated</span>
                  <strong>{formatIst(proj.updated_at)}</strong>
                </div>
                {isClient && (
                  <div className="proj-meta-item">
                    <span>Pending Invites</span>
                    <strong>{proj.pending_invitations_count ?? 0}</strong>
                  </div>
                )}
              </div>

              <div className="proj-card__actions">
                <button
                  type="button"
                  className="btn-bubble btn-bubble--outline dev-card-btn"
                  onClick={() => openDetailModal(proj)}
                >
                  <span>View Details</span>
                </button>

                <button
                  type="button"
                  className="btn-bubble btn-bubble--navy dev-card-btn"
                  onClick={() => onOpenWorkspace?.(proj.id)}
                >
                  <Sparkles size={14} aria-hidden="true" />
                  <span>Open Workspace</span>
                </button>

                {isClient && proj.status === 'ACTIVE' && !proj.assigned_developer && (
                  <button
                    type="button"
                    className="btn-bubble btn-bubble--outline dev-card-btn"
                    onClick={() => onOpenFindDevelopers?.()}
                  >
                    <Users size={14} aria-hidden="true" />
                    <span>Invite Developer</span>
                  </button>
                )}
              </div>
            </motion.article>
          ))}
        </div>
      )}

      {/* Project Details / Edit / Status Actions Modal */}
      {selectedProj && (
        <div
          className="dev-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="proj-detail-modal-title"
          onClick={() => setSelectedProj(null)}
        >
          <div className="dev-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="dev-modal-head">
              <div>
                <h3 id="proj-detail-modal-title" className="dev-modal-title">
                  {selectedProj.title}
                </h3>
                <div className="dev-modal-badges" style={{ marginTop: 6 }}>
                  <StatusPill status={selectedProj.status} />
                  {selectedProj.category && (
                    <span className="dev-chip dev-chip--orange">{selectedProj.category}</span>
                  )}
                </div>
              </div>
              <button
                type="button"
                className="dash-icon-btn"
                onClick={() => setSelectedProj(null)}
                aria-label="Close project details"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>

            <div className="dev-modal-body">
              {listError && (
                <div className="auth-alert auth-alert--error" role="alert">
                  <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
                  <span>{listError}</span>
                </div>
              )}

              {listNotice && (
                <div className="auth-alert auth-alert--success" role="status">
                  <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
                  <span>{listNotice}</span>
                </div>
              )}

              {editingProj && isClient ? (
                <form className="dev-form" onSubmit={handleSaveEdit}>
                  <div className="dev-two-col">
                    <div className="dev-field">
                      <label htmlFor="edit-proj-title" className="dev-label">
                        Project Name
                      </label>
                      <input
                        id="edit-proj-title"
                        type="text"
                        className="dev-input"
                        value={editForm.title}
                        onChange={(e) => setEditForm((f) => ({ ...f, title: e.target.value }))}
                      />
                    </div>
                    <div className="dev-field">
                      <label htmlFor="edit-proj-cat" className="dev-label">
                        Category
                      </label>
                      <select
                        id="edit-proj-cat"
                        className="dev-input"
                        value={editForm.category}
                        onChange={(e) => setEditForm((f) => ({ ...f, category: e.target.value }))}
                      >
                        {PROJECT_CATEGORIES.map((cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div className="dev-field">
                    <label htmlFor="edit-proj-desc" className="dev-label">
                      Description
                    </label>
                    <textarea
                      id="edit-proj-desc"
                      rows={3}
                      className="dev-input dev-textarea"
                      value={editForm.description}
                      onChange={(e) => setEditForm((f) => ({ ...f, description: e.target.value }))}
                    />
                  </div>

                  <div className="dev-two-col">
                    <div className="dev-field">
                      <label htmlFor="edit-proj-obj" className="dev-label">
                        Objectives
                      </label>
                      <textarea
                        id="edit-proj-obj"
                        rows={2}
                        className="dev-input dev-textarea"
                        value={editForm.objectives}
                        onChange={(e) => setEditForm((f) => ({ ...f, objectives: e.target.value }))}
                      />
                    </div>
                    <div className="dev-field">
                      <label htmlFor="edit-proj-feat" className="dev-label">
                        Expected Features
                      </label>
                      <textarea
                        id="edit-proj-feat"
                        rows={2}
                        className="dev-input dev-textarea"
                        value={editForm.expected_features}
                        onChange={(e) =>
                          setEditForm((f) => ({ ...f, expected_features: e.target.value }))
                        }
                      />
                    </div>
                  </div>

                  <div className="dev-two-col">
                    <div className="dev-field">
                      <label htmlFor="edit-proj-audience" className="dev-label">
                        Target Audience
                      </label>
                      <input
                        id="edit-proj-audience"
                        type="text"
                        className="dev-input"
                        value={editForm.target_audience}
                        onChange={(e) =>
                          setEditForm((f) => ({ ...f, target_audience: e.target.value }))
                        }
                      />
                    </div>
                    <div className="dev-field">
                      <label htmlFor="edit-proj-budget" className="dev-label">
                        Optional Budget
                      </label>
                      <input
                        id="edit-proj-budget"
                        type="text"
                        className="dev-input"
                        value={editForm.optional_budget}
                        onChange={(e) =>
                          setEditForm((f) => ({ ...f, optional_budget: e.target.value }))
                        }
                      />
                    </div>
                  </div>

                  <div className="dev-two-col">
                    <div className="dev-field">
                      <label htmlFor="edit-proj-date" className="dev-label">
                        Expected Completion Date
                      </label>
                      <input
                        id="edit-proj-date"
                        type="date"
                        className="dev-input"
                        value={editForm.expected_completion_date || ''}
                        onChange={(e) =>
                          setEditForm((f) => ({
                            ...f,
                            expected_completion_date: e.target.value,
                          }))
                        }
                      />
                    </div>

                    {selectedProj.status === 'DRAFT' && (
                      <div className="dev-field">
                        <label htmlFor="edit-proj-status" className="dev-label">
                          Status
                        </label>
                        <select
                          id="edit-proj-status"
                          className="dev-input"
                          value={editStatus}
                          onChange={(e) => setEditStatus(e.target.value)}
                        >
                          <option value="DRAFT">Keep DRAFT (Private)</option>
                          <option value="ACTIVE">Publish as ACTIVE</option>
                        </select>
                      </div>
                    )}
                  </div>

                  <TechTagInput
                    id="edit-proj-tech"
                    items={editForm.optional_technologies}
                    onChange={(tags) =>
                      setEditForm((f) => ({ ...f, optional_technologies: tags }))
                    }
                  />

                  <div className="proj-form-actions">
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline"
                      onClick={() => setEditingProj(false)}
                      disabled={Boolean(actionBusy)}
                    >
                      Cancel Editing
                    </button>
                    <button
                      type="submit"
                      className="btn-bubble btn-bubble--navy"
                      disabled={Boolean(actionBusy)}
                    >
                      {actionBusy === 'save' ? 'Saving...' : 'Save Changes'}
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <div className="proj-detail-grid">
                    <div className="proj-detail-box">
                      <h5>Description</h5>
                      <p>{selectedProj.description}</p>
                    </div>
                    <div className="proj-detail-box">
                      <h5>Objectives</h5>
                      <p>{selectedProj.objectives || 'Not specified yet'}</p>
                    </div>
                    <div className="proj-detail-box">
                      <h5>Expected Features</h5>
                      <p>{selectedProj.expected_features || 'Not specified yet'}</p>
                    </div>
                    <div className="proj-detail-box">
                      <h5>Participants &amp; Timeline</h5>
                      <p>
                        Client: {selectedProj.client?.username}
                        {'\n'}Assigned Developer:{' '}
                        {selectedProj.assigned_developer?.username || 'Unassigned'}
                        {'\n'}Target Audience: {selectedProj.target_audience || '—'}
                        {'\n'}Budget: {selectedProj.optional_budget || '—'}
                        {'\n'}Target Date: {selectedProj.expected_completion_date || '—'}
                      </p>
                    </div>
                  </div>

                  {selectedProj.optional_technologies?.length > 0 && (
                    <div className="dev-modal-section">
                      <h4>Optional Technologies</h4>
                      <div className="dev-chip-list">
                        {selectedProj.optional_technologies.map((tech) => (
                          <span key={tech} className="dev-chip dev-chip--blue">
                            {tech}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Workspace Modules Status */}
                  <div className="proj-planned-strip">
                    <span>
                      Workspace modules: <strong>Documents</strong> (Active) •{' '}
                      <strong>Clarifications</strong> (Active) •{' '}
                      <strong>Messages</strong> (Active) •{' '}
                      <strong>Project Briefs</strong> (Active) •{' '}
                      <strong>AI Analysis</strong> (AI service coming soon)
                    </span>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy dev-card-btn"
                      onClick={() => {
                        const targetId = selectedProj.id
                        setSelectedProj(null)
                        onOpenWorkspace?.(targetId)
                      }}
                    >
                      <span>Open Shared Workspace</span>
                    </button>
                  </div>

                  {/* Developer Request Completion */}
                  {!isClient && selectedProj.status === 'ACTIVE' && (
                    <div className="dev-modal-section">
                      <h4>Completion Request</h4>
                      {selectedProj.completion_requested ? (
                        <div className="proj-completion-flag">
                          <Clock3 size={15} aria-hidden="true" />
                          <span>
                            Completion requested on {formatIst(selectedProj.completion_requested_at)}.
                            Waiting for client approval.
                          </span>
                        </div>
                      ) : (
                        <div className="dev-form">
                          <textarea
                            rows={2}
                            className="dev-input dev-textarea"
                            placeholder="Optional handover note for client completion approval..."
                            value={completionNote}
                            onChange={(e) => setCompletionNote(e.target.value)}
                            maxLength={600}
                          />
                          <div>
                            <button
                              type="button"
                              className="proj-btn-success"
                              onClick={handleRequestCompletion}
                              disabled={Boolean(actionBusy)}
                            >
                              <Send size={14} aria-hidden="true" />
                              <span>
                                {actionBusy === 'request_completion'
                                  ? 'Submitting...'
                                  : 'Request Completion'}
                              </span>
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Client Approve Completion */}
                  {isClient && selectedProj.status === 'ACTIVE' && (
                    <div className="dev-modal-section">
                      <h4>Project Completion</h4>
                      {selectedProj.completion_requested ? (
                        <div className="proj-completion-flag" style={{ justifyContent: 'space-between', width: '100%' }}>
                          <span>
                            Developer requested completion on{' '}
                            {formatIst(selectedProj.completion_requested_at)}
                            {selectedProj.completion_request_note
                              ? ` — "${selectedProj.completion_request_note}"`
                              : ''}
                          </span>
                          <button
                            type="button"
                            className="proj-btn-success"
                            onClick={handleApproveCompletion}
                            disabled={Boolean(actionBusy)}
                          >
                            <CheckCircle2 size={15} aria-hidden="true" />
                            <span>
                              {actionBusy === 'approve_completion'
                                ? 'Approving...'
                                : 'Approve Completion'}
                            </span>
                          </button>
                        </div>
                      ) : (
                        <p className="dev-hint">
                          Completion can be approved once the accepted developer requests completion.
                        </p>
                      )}
                    </div>
                  )}

                  {/* Status History */}
                  <div className="dev-modal-section">
                    <h4>
                      <History
                        size={15}
                        style={{ display: 'inline', marginRight: 6, verticalAlign: '-2px' }}
                        aria-hidden="true"
                      />
                      Project Status History
                    </h4>
                    {selectedProj.status_history?.length > 0 ? (
                      <div className="proj-history-list">
                        {selectedProj.status_history.map((h) => (
                          <div key={h.id} className="proj-history-item">
                            <div>
                              <strong>
                                {h.event_type} ({h.previous_status ? `${h.previous_status} → ` : ''}
                                {h.new_status})
                              </strong>
                              <small>
                                By {h.actor_username}
                                {h.note ? ` — ${h.note}` : ''}
                              </small>
                            </div>
                            <span className="proj-history-time">
                              <Calendar
                                size={12}
                                style={{ display: 'inline', marginRight: 4, verticalAlign: '-1px' }}
                                aria-hidden="true"
                              />
                              {formatIst(h.created_at)}
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="dev-hint">No status history recorded yet.</p>
                    )}
                  </div>
                </>
              )}
            </div>

            {!editingProj && (
              <div className="dev-modal-foot">
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  {isClient &&
                    (selectedProj.status === 'DRAFT' || selectedProj.status === 'ACTIVE') && (
                      <button
                        type="button"
                        className="btn-bubble btn-bubble--outline"
                        onClick={() => setEditingProj(true)}
                      >
                        <Edit3 size={14} aria-hidden="true" />
                        <span>Edit Project</span>
                      </button>
                    )}

                  {isClient &&
                    (selectedProj.status === 'DRAFT' || selectedProj.status === 'ACTIVE') &&
                    (!confirmCancel ? (
                      <button
                        type="button"
                        className="proj-btn-danger"
                        onClick={() => setConfirmCancel(true)}
                      >
                        <XCircle size={14} aria-hidden="true" />
                        <span>Cancel Project</span>
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="proj-btn-danger"
                        onClick={handleCancelProject}
                        disabled={Boolean(actionBusy)}
                      >
                        <XCircle size={14} aria-hidden="true" />
                        <span>
                          {actionBusy === 'cancel' ? 'Cancelling...' : 'Confirm Cancel Project'}
                        </span>
                      </button>
                    ))}
                </div>

                <button
                  type="button"
                  className="btn-bubble btn-bubble--outline"
                  onClick={() => setSelectedProj(null)}
                >
                  Close
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </motion.section>
  )
}

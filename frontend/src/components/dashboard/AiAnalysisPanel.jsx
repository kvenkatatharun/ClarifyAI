import { useCallback, useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  BrainCircuit,
  CheckCircle2,
  Download,
  Edit3,
  FileWarning,
  HelpCircle,
  Loader2,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { SparkleEffect } from '../SparkleEffect'
import { ApiError, authApi } from '../../services/api'
import { useSparkleBursts } from '../../shared/useSparkleBursts'
import './ProjectsPanels.css'

const REPORT_CLASSIFIED_SECTIONS = [
  ['main_objectives', 'Main Objectives'],
  ['functional_requirements', 'Functional Requirements'],
  ['non_functional_requirements', 'Non-Functional Requirements'],
  ['expected_features', 'Expected Features'],
  ['technical_requirements', 'Explicit Technical Requirements'],
  ['assumptions_and_confirmations', 'Assumptions Requiring Confirmation'],
  ['suggested_technical_approach', 'Suggested Technical Approach'],
  ['suggested_development_plan', 'Suggested Development Plan'],
  ['confirmed_objectives', 'Confirmed Objectives'],
  ['final_functional_requirements', 'Final Functional Requirements'],
  ['final_non_functional_requirements', 'Final Non-Functional Requirements'],
  ['agreed_features', 'Agreed Features'],
  ['technology_decisions', 'Technology Decisions'],
  ['deliverables', 'Deliverables'],
  ['scope_and_exclusions', 'Scope & Exclusions'],
  ['dependencies', 'Dependencies'],
  ['remaining_assumptions', 'Remaining Assumptions'],
  ['agreed_milestones', 'Agreed Milestones / Plan'],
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

function ClassifiedItemsList({ items }) {
  if (!items || items.length === 0) return null
  return (
    <div className="ai-classified-list">
      {items.map((item, idx) => {
        const confirmed = item.classification === 'CLIENT_CONFIRMED'
        return (
          <div key={`${idx}-${item.text}`} className="ai-classified-item">
            <div className="ai-classified-item__top">
              <strong>{item.text}</strong>
              <span className={confirmed ? 'ai-badge-confirmed' : 'ai-badge-suggestion'}>
                {confirmed ? 'Client confirmed' : 'AI suggestion'}
              </span>
            </div>
            {confirmed && item.evidence && (
              <p className="ai-evidence-quote">Evidence: &ldquo;{item.evidence}&rdquo;</p>
            )}
          </div>
        )
      })}
    </div>
  )
}

export function AiAnalysisPanel({ accessToken, onUpdated }) {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [projects, setProjects] = useState([])
  const [selectedProjectId, setSelectedProjectId] = useState('')
  const [loadingProjects, setLoadingProjects] = useState(true)

  const [statusPayload, setStatusPayload] = useState(null)
  const [loadingStatus, setLoadingStatus] = useState(false)
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [noticeMsg, setNoticeMsg] = useState('')

  const [selectedReportId, setSelectedReportId] = useState('')
  const [actionBusy, setActionBusy] = useState('')

  // Draft report editing state
  const [editing, setEditing] = useState(false)
  const [editTitle, setEditTitle] = useState('')
  const [editSummary, setEditSummary] = useState('')
  const [editOverview, setEditOverview] = useState('')
  const [selectedQuestionIdx, setSelectedQuestionIdx] = useState({})
  const [questionEdits, setQuestionEdits] = useState({})

  useEffect(() => {
    let active = true
    authApi
      .listProjects(accessToken, { sort: 'updated_desc' })
      .then((res) => {
        if (!active) return
        const accepted = (res.projects || []).filter((p) => p.status !== 'DRAFT')
        setProjects(accepted)
        setSelectedProjectId((prev) =>
          accepted.some((p) => p.id === prev) ? prev : accepted[0]?.id || '',
        )
        setLoadingProjects(false)
      })
      .catch((err) => {
        if (!active) return
        setErrorMsg(err?.message || 'Unable to load accepted projects.')
        setLoadingProjects(false)
      })
    return () => {
      active = false
    }
  }, [accessToken])

  const loadAiStatus = useCallback(
    (pid, { quiet = false } = {}) => {
      if (!pid) return undefined
      if (!quiet) {
        setLoadingStatus(true)
        setErrorMsg('')
      }
      return authApi
        .getProjectAiStatus(accessToken, pid)
        .then((res) => {
          setStatusPayload(res)
          setSchemaMissing(res.schema_ready === false)
          const reps = res.reports || []
          setSelectedReportId((prev) =>
            reps.some((r) => r.id === prev) ? prev : reps[0]?.id || '',
          )
          setLoadingStatus(false)
        })
        .catch((err) => {
          if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
            setSchemaMissing(true)
          }
          setErrorMsg(err?.message || 'Unable to load AI analysis status.')
          setLoadingStatus(false)
        })
    },
    [accessToken],
  )

  useEffect(() => {
    if (!selectedProjectId) return undefined
    let active = true
    authApi
      .getProjectAiStatus(accessToken, selectedProjectId)
      .then((res) => {
        if (!active) return
        setStatusPayload(res)
        setSchemaMissing(res.schema_ready === false)
        const reps = res.reports || []
        setSelectedReportId((prev) =>
          reps.some((r) => r.id === prev) ? prev : reps[0]?.id || '',
        )
        setLoadingStatus(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load AI analysis status.')
        setLoadingStatus(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, selectedProjectId])

  const activeRun = statusPayload?.active_run || null

  // Poll every 3s cleanly using lightweight mode (?poll=1) while QUEUED / RUNNING,
  // fetching the full report JSONB only once the active job transitions to finished.
  useEffect(() => {
    if (!selectedProjectId || !activeRun) return undefined
    let cancelled = false
    const timer = window.setInterval(() => {
      authApi
        .getProjectAiStatus(accessToken, selectedProjectId, { poll: true })
        .then((res) => {
          if (cancelled) return
          if (!res.active_run) {
            loadAiStatus(selectedProjectId, { quiet: true })
            return
          }
          setStatusPayload((prev) => ({
            ...(prev || {}),
            ai_config: res.ai_config || prev?.ai_config,
            schema_ready: res.schema_ready,
            project_status: res.project_status,
            runs: res.runs || prev?.runs || [],
            active_run: res.active_run || null,
          }))
        })
        .catch(() => {})
    }, 3000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [accessToken, selectedProjectId, activeRun, loadAiStatus])

  const selectedProject = projects.find((p) => p.id === selectedProjectId) || null
  const runs = statusPayload?.runs || []
  const latestRun = runs[0] || null
  const reports = statusPayload?.reports || []
  const currentReport = reports.find((r) => r.id === selectedReportId) || reports[0] || null
  const aiConfig = statusPayload?.ai_config || {}

  const handleStartAnalysis = async (runMode, event) => {
    if (!selectedProjectId || actionBusy || activeRun) return
    if (event) triggerBurst(event)
    setActionBusy(runMode)
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.startProjectAiAnalysis(accessToken, selectedProjectId, runMode)
      setNoticeMsg(res.message || 'AI analysis started in background.')
      await loadAiStatus(selectedProjectId, { quiet: true })
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to start AI analysis.')
    } finally {
      setActionBusy('')
    }
  }

  const handleRetryRun = async (runId) => {
    if (!selectedProjectId || actionBusy || activeRun) return
    setActionBusy('retry')
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.retryAiRun(accessToken, selectedProjectId, runId)
      setNoticeMsg(res.message || 'AI retry queued.')
      await loadAiStatus(selectedProjectId, { quiet: true })
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to retry AI run.')
    } finally {
      setActionBusy('')
    }
  }

  const beginEdit = (rep) => {
    setEditTitle(rep.title || '')
    setEditSummary(rep.summary || '')
    setEditOverview(rep.structured_content?.project_overview || '')
    setEditing(true)
    setErrorMsg('')
    setNoticeMsg('')
  }

  const handleSaveEdit = async (e) => {
    e.preventDefault()
    if (!currentReport || actionBusy) return
    setActionBusy('save_edit')
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.editAiReport(accessToken, selectedProjectId, currentReport.id, {
        title: editTitle,
        summary: editSummary,
        structured_content: {
          ...currentReport.structured_content,
          project_overview: editOverview,
        },
      })
      setEditing(false)
      setNoticeMsg(res.message || 'Draft report saved.')
      await loadAiStatus(selectedProjectId, { quiet: true })
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to save report edits.')
    } finally {
      setActionBusy('')
    }
  }

  const handleSendQuestions = async () => {
    if (!currentReport || actionBusy) return
    const allQs = currentReport.suggested_questions || []
    const chosen = allQs
      .map((q, idx) => ({
        selected: selectedQuestionIdx[idx] !== false,
        question_text: questionEdits[idx] !== undefined ? questionEdits[idx] : q.question_text,
        context_note: q.context_note || q.target_topic || '',
      }))
      .filter((q) => q.selected && q.question_text.trim().length >= 5)

    if (chosen.length === 0) {
      setErrorMsg('Select at least one clarification question (5+ characters) to send.')
      return
    }

    setActionBusy('send_questions')
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.sendAiQuestions(
        accessToken,
        selectedProjectId,
        currentReport.id,
        chosen,
      )
      setNoticeMsg(res.message || 'Clarification questions sent to client.')
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to send clarification questions.')
    } finally {
      setActionBusy('')
    }
  }

  const handleApprove = async () => {
    if (!currentReport || actionBusy) return
    setActionBusy('approve')
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.approveAiReport(accessToken, selectedProjectId, currentReport.id)
      setEditing(false)
      setNoticeMsg(res.message || 'Report approved and PDF generated.')
      await loadAiStatus(selectedProjectId, { quiet: true })
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to approve report.')
    } finally {
      setActionBusy('')
    }
  }

  const handleSendToClient = async () => {
    if (!currentReport || actionBusy) return
    setActionBusy('send_client')
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.sendAiReportToClient(
        accessToken,
        selectedProjectId,
        currentReport.id,
      )
      setNoticeMsg(res.message || 'PDF report delivered through Project Chat.')
      await loadAiStatus(selectedProjectId, { quiet: true })
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to send report to client.')
    } finally {
      setActionBusy('')
    }
  }

  const handleDownloadPdf = async () => {
    if (!currentReport || actionBusy) return
    setActionBusy('pdf')
    setErrorMsg('')
    try {
      const res = await authApi.downloadAiReportPdf(
        accessToken,
        selectedProjectId,
        currentReport.id,
      )
      if (res.download_url) {
        window.open(res.download_url, '_blank', 'noopener,noreferrer')
      }
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to open PDF.')
    } finally {
      setActionBusy('')
    }
  }

  const sc = currentReport?.structured_content || {}

  return (
    <motion.section
      className="dash-panel proj-wrap"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="ai-analysis-heading"
    >
      <div className="dash-panel__head">
        <div className="dash-panel__title-group">
          <span className="dash-panel__icon" aria-hidden="true">
            <BrainCircuit size={20} />
          </span>
          <div>
            <h2 id="ai-analysis-heading" className="dash-panel__title">
              AI Requirements Analysis Workspace
            </h2>
            <p className="dash-panel__subtitle">
              Start Gemini analysis on accepted projects, edit findings, approve PDFs, and share
              summaries through Project Chat.
            </p>
          </div>
        </div>
        <span className="dash-role-pill">
          {aiConfig.configured ? `Gemini Ready (${aiConfig.model})` : 'AI Unconfigured'}
        </span>
      </div>

      {!loadingProjects && projects.length > 0 && (
        <div className="ws-selector-bar">
          <label htmlFor="ai-project-select" className="ws-selector-bar__label">
            Accepted Project
          </label>
          <select
            id="ai-project-select"
            className="dev-input ws-selector-bar__select"
            value={selectedProjectId}
            onChange={(e) => {
              setEditing(false)
              setSelectedReportId('')
              setSelectedProjectId(e.target.value)
            }}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.status}) — Client: {p.client?.username}
              </option>
            ))}
          </select>
        </div>
      )}

      {errorMsg && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}
      {noticeMsg && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{noticeMsg}</span>
        </div>
      )}

      {schemaMissing ? (
        <div className="dash-empty-box">
          <ShieldCheck size={24} aria-hidden="true" />
          <strong>Phase 5 Database Migration Required</strong>
          <p>
            Run backend/phase5_migration.sql in Supabase SQL Editor to enable AI runs and reports.
          </p>
        </div>
      ) : loadingProjects ? (
        <div className="dash-loading-card">
          <Loader2 size={20} className="spin-icon" aria-hidden="true" />
          <span>Loading your accepted projects...</span>
        </div>
      ) : !selectedProject ? (
        <div className="dash-empty-box">
          <BrainCircuit size={26} aria-hidden="true" />
          <strong>No accepted projects yet</strong>
          <p>
            AI analysis is unlocked only for projects you have accepted in Incoming Invitations.
          </p>
        </div>
      ) : loadingStatus && !statusPayload ? (
        <div className="dash-loading-card">
          <Loader2 size={20} className="spin-icon" aria-hidden="true" />
          <span>Checking AI job status and report versions...</span>
        </div>
      ) : (
        <>
          {!aiConfig.configured && (
            <div className="auth-alert auth-alert--error" role="status">
              <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
              <span>
                AI provider is not configured on the backend. Add <code>AI_PROVIDER=gemini</code>,{' '}
                <code>AI_API_KEY</code>, and <code>AI_MODEL=gemini-4-hydrogen</code> to{' '}
                <code>backend/.env</code> and restart Flask.
              </span>
            </div>
          )}

          {/* Background Job Trigger & Status Controls */}
          <div className="ai-actions-bar">
            {selectedProject.status === 'ACTIVE' && (
              <>
                <button
                  type="button"
                  className="btn-bubble btn-bubble--navy btn-sparkle-host"
                  disabled={!aiConfig.configured || Boolean(activeRun) || Boolean(actionBusy)}
                  onClick={(e) =>
                    handleStartAnalysis(reports.length > 0 ? 'REANALYSIS' : 'INITIAL_ANALYSIS', e)
                  }
                >
                  <SparkleEffect bursts={bursts} />
                  {activeRun ? (
                    <>
                      <Loader2 size={15} className="spin-icon" aria-hidden="true" />
                      <span>Analysis Running ({activeRun.status})...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles size={15} aria-hidden="true" />
                      <span>
                        {reports.length > 0 ? 'Re-Analyze Updated Info' : 'Start AI Analysis'}
                      </span>
                    </>
                  )}
                </button>

                <button
                  type="button"
                  className="btn-bubble btn-bubble--outline"
                  disabled={!aiConfig.configured || Boolean(activeRun) || Boolean(actionBusy)}
                  onClick={(e) => handleStartAnalysis('FINAL_BRIEF', e)}
                >
                  <BrainCircuit size={15} aria-hidden="true" />
                  <span>Generate Final Project Brief</span>
                </button>
              </>
            )}

            <button
              type="button"
              className="proj-tab-btn"
              onClick={() => loadAiStatus(selectedProjectId)}
              disabled={loadingStatus}
            >
              <RefreshCw
                size={13}
                style={{ display: 'inline', marginRight: 5 }}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>

          {activeRun && (
            <div className="ai-run-banner" role="status">
              <div>
                <strong>Background Job In Progress — {activeRun.run_mode}</strong>
                <div className="dev-hint">
                  Status: {activeRun.status} (Attempt #{activeRun.attempt_number}) • Checking
                  automatically every 3s...
                </div>
              </div>
              <Loader2 size={20} className="spin-icon" aria-hidden="true" />
            </div>
          )}

          {!activeRun &&
            latestRun &&
            ['FAILED', 'TIMED_OUT', 'RATE_LIMITED'].includes(latestRun.status) && (
              <div className="ai-run-banner ai-run-banner--error" role="alert">
                <div>
                  <strong>
                    Last Run {latestRun.status} (Attempt #{latestRun.attempt_number})
                  </strong>
                  <div className="dev-hint">
                    {latestRun.error_message}
                    {latestRun.retry_after_seconds
                      ? ` Recommended cooldown: ${latestRun.retry_after_seconds}s.`
                      : ''}
                  </div>
                </div>
                {selectedProject.status === 'ACTIVE' && (
                  <button
                    type="button"
                    className="btn-bubble btn-bubble--navy dev-card-btn"
                    onClick={() => handleRetryRun(latestRun.id)}
                    disabled={Boolean(actionBusy)}
                  >
                    <RefreshCw size={14} aria-hidden="true" />
                    <span>{actionBusy === 'retry' ? 'Retrying...' : 'Retry Analysis'}</span>
                  </button>
                )}
              </div>
            )}

          {statusPayload?.brief?.status === 'CHANGES_REQUESTED' && (
            <div className="ai-unreadable-card" role="status">
              <strong>Client Requested Changes on Published Brief</strong>
              <span>
                Review the client&rsquo;s latest feedback in Messages, then run Re-Analyze or
                Generate Final Project Brief to create a new version without overwriting history.
              </span>
            </div>
          )}

          {/* Report Versions Tabs */}
          {reports.length > 0 && (
            <div className="proj-status-tabs" role="tablist" aria-label="AI Report Versions">
              {reports.map((rep) => (
                <button
                  key={rep.id}
                  type="button"
                  role="tab"
                  aria-selected={currentReport?.id === rep.id}
                  className={`proj-tab-btn ${currentReport?.id === rep.id ? 'proj-tab-btn--active' : ''}`}
                  onClick={() => {
                    setEditing(false)
                    setSelectedReportId(rep.id)
                  }}
                >
                  {rep.report_kind === 'FINAL_BRIEF' ? 'Final Brief' : 'Analysis'} v
                  {rep.version_number} ({rep.status})
                </button>
              ))}
            </div>
          )}

          {/* Selected Report Content */}
          {!currentReport ? (
            <div className="dash-empty-box">
              <Sparkles size={24} aria-hidden="true" />
              <strong>No AI analysis reports yet</strong>
              <p>
                Click &ldquo;Start AI Analysis&rdquo; above to extract confirmed requirements, gaps,
                conflicts, and clarification questions for {selectedProject.title}.
              </p>
            </div>
          ) : (
            <div className="proj-wrap">
              {/* Unreadable Documents Warning */}
              {(currentReport.unreadable_documents || []).length > 0 && (
                <div className="ai-unreadable-card">
                  <strong>
                    <FileWarning
                      size={15}
                      style={{ display: 'inline', marginRight: 6 }}
                      aria-hidden="true"
                    />
                    Unreadable Supporting Documents (Not Parsed by AI)
                  </strong>
                  <ul>
                    {currentReport.unreadable_documents.map((ud, i) => (
                      <li key={ud.id || i}>
                        <strong>{ud.file_name}:</strong> {ud.reason}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Header + Actions */}
              <div className="ws-brief-card">
                <div style={{ flex: 1, minWidth: 240 }}>
                  <div className="dev-modal-badges" style={{ marginBottom: 6 }}>
                    <span className="dash-role-pill dash-role-pill--sm">
                      v{currentReport.version_number} • {currentReport.status}
                    </span>
                    <span className="dev-chip dev-chip--orange">{currentReport.report_kind}</span>
                    <span className="dev-chip dev-chip--blue">{currentReport.visibility_scope}</span>
                  </div>
                  <h3 style={{ margin: '4px 0', color: 'var(--navy)' }}>{currentReport.title}</h3>
                  <p className="dev-hint" style={{ margin: '4px 0' }}>
                    {currentReport.summary}
                  </p>
                  <small style={{ color: 'var(--text-muted)' }}>
                    Created: {formatIst(currentReport.created_at)}
                    {currentReport.approved_at
                      ? ` • Approved & Locked: ${formatIst(currentReport.approved_at)}`
                      : ''}
                    {currentReport.sent_at ? ` • Sent: ${formatIst(currentReport.sent_at)}` : ''}
                  </small>
                </div>

                <div className="ai-actions-bar">
                  {currentReport.status === 'DRAFT_REVIEW' && !editing && (
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline dev-card-btn"
                      onClick={() => beginEdit(currentReport)}
                      disabled={Boolean(actionBusy)}
                    >
                      <Edit3 size={14} aria-hidden="true" />
                      <span>Edit Draft</span>
                    </button>
                  )}

                  {currentReport.status === 'DRAFT_REVIEW' && (
                    <button
                      type="button"
                      className="proj-btn-success"
                      onClick={handleApprove}
                      disabled={Boolean(actionBusy)}
                    >
                      <CheckCircle2 size={14} aria-hidden="true" />
                      <span>
                        {actionBusy === 'approve'
                          ? 'Approving & Generating PDF...'
                          : 'Approve & Lock PDF'}
                      </span>
                    </button>
                  )}

                  {currentReport.pdf_document_id && (
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline dev-card-btn"
                      onClick={handleDownloadPdf}
                      disabled={Boolean(actionBusy)}
                    >
                      <Download size={14} aria-hidden="true" />
                      <span>Preview / Download PDF</span>
                    </button>
                  )}

                  {currentReport.status === 'APPROVED' && (
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy dev-card-btn"
                      onClick={handleSendToClient}
                      disabled={Boolean(actionBusy)}
                    >
                      <Send size={14} aria-hidden="true" />
                      <span>
                        {actionBusy === 'send_client'
                          ? 'Sending via Chat...'
                          : 'Send to Client (Chat)'}
                      </span>
                    </button>
                  )}
                </div>
              </div>

              {editing ? (
                <form className="ws-doc-upload-card" onSubmit={handleSaveEdit}>
                  <strong style={{ color: 'var(--navy)' }}>
                    Edit Draft Report (Approved versions lock permanently; AI suggestions convert to
                    Client Confirmed only when the client accepts them)
                  </strong>
                  <div className="dev-field">
                    <label htmlFor="ai-edit-title" className="dev-label">
                      Report Title
                    </label>
                    <input
                      id="ai-edit-title"
                      type="text"
                      className="dev-input"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      maxLength={160}
                    />
                  </div>
                  <div className="dev-field">
                    <label htmlFor="ai-edit-summary" className="dev-label">
                      Executive Summary (included in PDF &amp; Project Chat)
                    </label>
                    <textarea
                      id="ai-edit-summary"
                      rows={3}
                      className="dev-input dev-textarea"
                      value={editSummary}
                      onChange={(e) => setEditSummary(e.target.value)}
                      maxLength={1500}
                    />
                  </div>
                  <div className="dev-field">
                    <label htmlFor="ai-edit-overview" className="dev-label">
                      Project Overview
                    </label>
                    <textarea
                      id="ai-edit-overview"
                      rows={3}
                      className="dev-input dev-textarea"
                      value={editOverview}
                      onChange={(e) => setEditOverview(e.target.value)}
                      maxLength={2500}
                    />
                  </div>
                  <div className="proj-form-actions">
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline"
                      onClick={() => setEditing(false)}
                      disabled={Boolean(actionBusy)}
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="btn-bubble btn-bubble--navy"
                      disabled={Boolean(actionBusy)}
                    >
                      {actionBusy === 'save_edit' ? 'Saving...' : 'Save Draft Changes'}
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  {sc.project_overview && (
                    <div className="proj-detail-box">
                      <h5>Project Overview</h5>
                      <p>{sc.project_overview}</p>
                    </div>
                  )}

                  {REPORT_CLASSIFIED_SECTIONS.map(([key, label]) => {
                    const arr = sc[key]
                    if (!arr || arr.length === 0) return null
                    return (
                      <div key={key} className="dev-modal-section">
                        <h4>{label}</h4>
                        <ClassifiedItemsList items={arr} />
                      </div>
                    )
                  })}

                  {(sc.missing_information || []).length > 0 && (
                    <div className="dev-modal-section">
                      <h4>Missing Information</h4>
                      <div className="ai-classified-list">
                        {sc.missing_information.map((m, idx) => (
                          <div key={idx} className="ai-classified-item">
                            <strong>{m.item}</strong>
                            {m.impact && <small style={{ color: 'var(--text-muted)' }}>Impact: {m.impact}</small>}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {(sc.ambiguous_statements || []).length > 0 && (
                    <div className="dev-modal-section">
                      <h4>Ambiguous Statements</h4>
                      <div className="ai-classified-list">
                        {sc.ambiguous_statements.map((a, idx) => (
                          <div key={idx} className="ai-classified-item">
                            <strong>{a.statement}</strong>
                            {a.clarification_needed && (
                              <small style={{ color: 'var(--text-muted)' }}>
                                Needed: {a.clarification_needed}
                              </small>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {(sc.conflicting_requirements || []).length > 0 && (
                    <div className="dev-modal-section">
                      <h4>Conflicting Requirements</h4>
                      <div className="ai-classified-list">
                        {sc.conflicting_requirements.map((c, idx) => (
                          <div key={idx} className="ai-classified-item">
                            <strong>{c.conflict}</strong>
                            {c.details && <small style={{ color: 'var(--text-muted)' }}>{c.details}</small>}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {(sc.unresolved_items || []).length > 0 && (
                    <div className="dev-modal-section">
                      <h4>Unresolved Items</h4>
                      <ul style={{ margin: 0, paddingLeft: 20, color: 'var(--navy)' }}>
                        {sc.unresolved_items.map((u, idx) => (
                          <li key={idx}>{u}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Suggested Clarification Questions -> edit & push to Client Clarifications */}
                  {(currentReport.suggested_questions || []).length > 0 && (
                    <div className="ws-doc-upload-card">
                      <div className="dash-panel__head" style={{ marginBottom: 0 }}>
                        <strong style={{ color: 'var(--navy)' }}>
                          <HelpCircle
                            size={15}
                            style={{ display: 'inline', marginRight: 6 }}
                            aria-hidden="true"
                          />
                          AI-Suggested Clarification Questions (Edit &amp; Approve Before Sending)
                        </strong>
                        {selectedProject.status === 'ACTIVE' && (
                          <button
                            type="button"
                            className="btn-bubble btn-bubble--navy dev-card-btn"
                            onClick={handleSendQuestions}
                            disabled={Boolean(actionBusy)}
                          >
                            <Send size={13} aria-hidden="true" />
                            <span>
                              {actionBusy === 'send_questions'
                                ? 'Sending...'
                                : 'Send Selected Questions to Client'}
                            </span>
                          </button>
                        )}
                      </div>
                      {currentReport.suggested_questions.map((q, idx) => (
                        <div key={idx} className="ai-classified-item">
                          <label
                            style={{
                              display: 'flex',
                              alignItems: 'center',
                              gap: 8,
                              fontSize: '0.84rem',
                              fontWeight: 700,
                              color: 'var(--navy)',
                            }}
                          >
                            <input
                              type="checkbox"
                              checked={selectedQuestionIdx[idx] !== false}
                              onChange={(e) =>
                                setSelectedQuestionIdx((prev) => ({
                                  ...prev,
                                  [idx]: e.target.checked,
                                }))
                              }
                            />
                            <span>Include ({q.target_topic || 'Clarification'})</span>
                          </label>
                          <input
                            type="text"
                            className="dev-input"
                            value={
                              questionEdits[idx] !== undefined
                                ? questionEdits[idx]
                                : q.question_text
                            }
                            onChange={(e) =>
                              setQuestionEdits((prev) => ({ ...prev, [idx]: e.target.value }))
                            }
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </>
      )}
    </motion.section>
  )
}

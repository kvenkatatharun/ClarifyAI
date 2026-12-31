import { useCallback, useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  BrainCircuit,
  Calendar,
  CheckCircle2,
  CornerDownRight,
  Download,
  FileCheck2,
  FileText,
  HelpCircle,
  History,
  Info,
  Loader2,
  MessageSquare,
  Paperclip,
  Send,
  ShieldCheck,
  Sparkles,
  Upload,
  X,
} from 'lucide-react'
import { SparkleEffect } from '../SparkleEffect'
import { ApiError, authApi } from '../../services/api'
import { useSparkleBursts } from '../../shared/useSparkleBursts'
import { ClientProfileInfoBlock } from './ClientProfileInfoBlock'
import './ProjectsPanels.css'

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

function formatBytes(bytes) {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function useCollaborativeProjects(accessToken, role, lockedProject) {
  const [projects, setProjects] = useState(() => (lockedProject ? [lockedProject] : []))
  const [selectedId, setSelectedId] = useState(() => lockedProject?.id || '')
  const [loadingProjects, setLoadingProjects] = useState(() => !lockedProject)
  const [projectsSchemaMissing, setProjectsSchemaMissing] = useState(false)
  const [projectsError, setProjectsError] = useState('')

  useEffect(() => {
    if (lockedProject) return undefined
    let active = true
    authApi
      .listProjects(accessToken, { sort: 'updated_desc' })
      .then((res) => {
        if (!active) return
        setProjectsSchemaMissing(res.schema_ready === false)
        const all = res.projects || []
        const collaborative = all.filter(
          (p) => p.status !== 'DRAFT' && (role === 'developer' || Boolean(p.assigned_developer)),
        )
        setProjects(collaborative)
        setSelectedId((prev) =>
          collaborative.some((c) => c.id === prev) ? prev : collaborative[0]?.id || '',
        )
        setLoadingProjects(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setProjectsSchemaMissing(true)
        }
        setProjectsError(err?.message || 'Unable to load projects.')
        setLoadingProjects(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, role, lockedProject])

  const activeProject = lockedProject || projects.find((p) => p.id === selectedId) || null
  return {
    projects,
    selectedId: activeProject?.id || '',
    setSelectedId,
    activeProject,
    loadingProjects,
    projectsSchemaMissing,
    projectsError,
  }
}

export function ProjectDocumentsWidget({
  accessToken,
  projectId,
  canUpload = true,
  initialDocuments = null,
  onUpdated,
}) {
  const [docs, setDocs] = useState(() => initialDocuments || [])
  const [docsTotal, setDocsTotal] = useState(() => (initialDocuments ? initialDocuments.length : 0))
  const [docsHasMore, setDocsHasMore] = useState(false)
  const [loadingMoreDocs, setLoadingMoreDocs] = useState(false)
  const [loading, setLoading] = useState(() => initialDocuments === null)
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [noticeMsg, setNoticeMsg] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(null)
  const [downloadingId, setDownloadingId] = useState('')
  const [selectedFile, setSelectedFile] = useState(null)
  const [category, setCategory] = useState('REQUIREMENT_DOC')
  const [description, setDescription] = useState('')
  const docFileInputRef = useRef(null)
  const uploadLockRef = useRef(false)

  const loadDocumentsPage = useCallback(
    async ({ offset = 0, append = false } = {}) => {
      if (!projectId) return
      if (!append) {
        setLoading(true)
      } else {
        setLoadingMoreDocs(true)
      }
      setErrorMsg('')
      try {
        const res = await authApi.listProjectDocuments(accessToken, projectId, {
          limit: 25,
          offset,
        })
        const nextDocs = res.documents || []
        setDocs((prev) => (append ? [...prev, ...nextDocs] : nextDocs))
        setDocsTotal(typeof res.total === 'number' ? res.total : nextDocs.length)
        setDocsHasMore(Boolean(res.has_more))
        setSchemaMissing(res.schema_ready === false)
      } catch (err) {
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load documents.')
      } finally {
        setLoading(false)
        setLoadingMoreDocs(false)
      }
    },
    [accessToken, projectId],
  )

  useEffect(() => {
    if (initialDocuments !== null || !projectId) return undefined
    let active = true
    authApi
      .listProjectDocuments(accessToken, projectId, { limit: 25, offset: 0 })
      .then((res) => {
        if (!active) return
        const nextDocs = res.documents || []
        setDocs(nextDocs)
        setDocsTotal(typeof res.total === 'number' ? res.total : nextDocs.length)
        setDocsHasMore(Boolean(res.has_more))
        setSchemaMissing(res.schema_ready === false)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load documents.')
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, projectId, initialDocuments])

  const refreshDocs = async () => {
    await loadDocumentsPage({ offset: 0, append: false })
  }

  const handleUpload = async (e) => {
    e.preventDefault()
    if (!selectedFile || uploading || uploadLockRef.current) return
    uploadLockRef.current = true
    setUploading(true)
    setUploadProgress(0)
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.uploadProjectDocument(
        accessToken,
        projectId,
        selectedFile,
        category,
        description,
        (pct) => setUploadProgress(pct),
      )
      setSelectedFile(null)
      if (docFileInputRef.current) docFileInputRef.current.value = ''
      setDescription('')
      setNoticeMsg(res.message || 'Document uploaded securely.')
      await refreshDocs()
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to upload document.')
    } finally {
      uploadLockRef.current = false
      setUploading(false)
      setUploadProgress(null)
    }
  }

  const handleDownload = async (docId) => {
    if (downloadingId) return
    setDownloadingId(docId)
    setErrorMsg('')
    try {
      const res = await authApi.getDocumentDownload(accessToken, projectId, docId)
      if (res.download_url) {
        window.open(res.download_url, '_blank', 'noopener,noreferrer')
      }
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to authorize document download.')
    } finally {
      setDownloadingId('')
    }
  }

  return (
    <div className="proj-wrap">
      {errorMsg && (
        <div className="auth-alert auth-alert--error clarify-retry-row" role="alert">
          <div className="clarify-retry-row__msg">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
          {!schemaMissing && (
            <button
              type="button"
              className="btn-bubble btn-bubble--outline dev-card-btn"
              onClick={() => refreshDocs()}
              disabled={loading || uploading}
            >
              Retry
            </button>
          )}
        </div>
      )}
      {noticeMsg && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{noticeMsg}</span>
        </div>
      )}

      {canUpload && !schemaMissing && (
        <form className="ws-doc-upload-card" onSubmit={handleUpload}>
          <div className="proj-ai-notice" style={{ marginBottom: 4 }} role="note">
            <Info size={16} aria-hidden="true" />
            <span>
              Uploaded documents and project notes may be processed by ClarifyAI&rsquo;s external
              Gemini AI service when the developer runs requirements analysis.
            </span>
          </div>
          <div className="ws-doc-upload-row">
            <input
              ref={docFileInputRef}
              type="file"
              className="dev-input"
              aria-label="Choose project document"
              accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              disabled={uploading}
            />
            <select
              className="dev-input dev-select-sm"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              aria-label="Document category"
              disabled={uploading}
            >
              <option value="REQUIREMENT_DOC">Requirement Doc</option>
              <option value="CLARIFICATION_SUPPORT">Clarification Support</option>
              <option value="GENERAL">General File</option>
            </select>
            <button
              type="submit"
              className="btn-bubble btn-bubble--navy dev-card-btn"
              disabled={!selectedFile || uploading}
            >
              {uploading ? (
                <>
                  <Loader2 size={14} className="spin-icon" aria-hidden="true" />
                  <span>Uploading...</span>
                </>
              ) : (
                <>
                  <Upload size={14} aria-hidden="true" />
                  <span>Upload</span>
                </>
              )}
            </button>
          </div>
          <input
            type="text"
            className="dev-input"
            placeholder="Optional note about this document (PDF, DOCX, TXT, MD, PNG, JPG, WebP — max 10 MB)..."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            maxLength={280}
            disabled={uploading}
          />
          {uploadProgress !== null && (
            <div className="ws-upload-progress" role="status" aria-live="polite">
              <div className="ws-upload-progress__meta">
                <span>Uploading document to private storage...</span>
                <strong>{uploadProgress}%</strong>
              </div>
              <div className="ws-upload-progress__track">
                <div
                  className="ws-upload-progress__bar"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            </div>
          )}
        </form>
      )}

      {schemaMissing ? (
        <div className="dash-empty-box">
          <ShieldCheck size={24} aria-hidden="true" />
          <strong>Phase 4 Migration Required</strong>
          <p>Run the Phase 4 SQL migration to enable private project document storage.</p>
        </div>
      ) : loading ? (
        <div className="clarify-skeleton-list" role="status" aria-label="Loading private documents">
          <div className="clarify-skeleton-row" />
          <div className="clarify-skeleton-row" />
        </div>
      ) : docs.length === 0 ? (
        <div className="dash-empty-box">
          <FileText size={24} aria-hidden="true" />
          <strong>No documents yet</strong>
          <p>Uploaded requirement specifications and supporting files stay private to this project.</p>
        </div>
      ) : (
        <>
          <div className="ws-doc-list">
            {docs.map((doc) => (
              <div key={doc.id} className="ws-doc-row">
                <div className="ws-doc-row__info">
                  <span className="ws-doc-row__icon" aria-hidden="true">
                    <FileText size={18} />
                  </span>
                  <div className="ws-doc-row__meta">
                    <strong>{doc.file_name}</strong>
                    <small>
                      {doc.category} • {formatBytes(doc.file_size)} • By {doc.uploaded_by_username} (
                      {doc.uploader_role}) • {formatIst(doc.created_at)}
                    </small>
                    {doc.description && <small>{doc.description}</small>}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-bubble btn-bubble--outline dev-card-btn"
                  onClick={() => handleDownload(doc.id)}
                  disabled={downloadingId === doc.id}
                >
                  <Download size={14} aria-hidden="true" />
                  <span>{downloadingId === doc.id ? 'Signing...' : 'Download'}</span>
                </button>
              </div>
            ))}
          </div>
          {docsHasMore && (
            <div style={{ display: 'flex', justifyContent: 'center', marginTop: 8 }}>
              <button
                type="button"
                className="btn-bubble btn-bubble--outline dev-card-btn"
                onClick={() => loadDocumentsPage({ offset: docs.length, append: true })}
                disabled={loadingMoreDocs}
              >
                {loadingMoreDocs
                  ? 'Loading...'
                  : `Load More Documents (${docs.length} of ${docsTotal})`}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}

export function ClarificationsSection({ accessToken, role, lockedProject = null, onUpdated }) {
  const shouldReduceMotion = useReducedMotion()
  const isDeveloper = role === 'developer'
  const {
    projects,
    selectedId,
    setSelectedId,
    activeProject,
    loadingProjects,
    projectsSchemaMissing,
    projectsError,
  } = useCollaborativeProjects(accessToken, role, lockedProject)

  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(() => Boolean(lockedProject?.id))
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [noticeMsg, setNoticeMsg] = useState('')

  const [questionText, setQuestionText] = useState('')
  const [contextNote, setContextNote] = useState('')
  const [followUpOf, setFollowUpOf] = useState('')
  const [submittingQuestion, setSubmittingQuestion] = useState(false)

  const [answerDrafts, setAnswerDrafts] = useState({})
  const [answerFiles, setAnswerFiles] = useState({})
  const [submittingAnswerId, setSubmittingAnswerId] = useState('')
  const [resolvingId, setResolvingId] = useState('')
  const [downloadingDocId, setDownloadingDocId] = useState('')

  const effectiveProjectId = lockedProject?.id || selectedId

  useEffect(() => {
    if (!effectiveProjectId) return undefined
    let active = true
    authApi
      .listClarifications(accessToken, effectiveProjectId)
      .then((res) => {
        if (!active) return
        setItems(res.clarifications || [])
        setSchemaMissing(res.schema_ready === false)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load clarifications.')
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, effectiveProjectId])

  const reloadClarifications = useCallback(async () => {
    if (!effectiveProjectId) return
    const res = await authApi.listClarifications(accessToken, effectiveProjectId)
    setItems(res.clarifications || [])
  }, [accessToken, effectiveProjectId])

  const handleAskQuestion = async (e) => {
    e.preventDefault()
    if (!effectiveProjectId || submittingQuestion) return
    setSubmittingQuestion(true)
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.createClarification(accessToken, effectiveProjectId, {
        question_text: questionText,
        context_note: contextNote,
        follow_up_of: followUpOf || null,
      })
      setQuestionText('')
      setContextNote('')
      setFollowUpOf('')
      setNoticeMsg(res.message || 'Clarification question sent.')
      await reloadClarifications()
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to send clarification question.')
    } finally {
      setSubmittingQuestion(false)
    }
  }

  const handleAnswer = async (clarId, e) => {
    e.preventDefault()
    if (!effectiveProjectId || submittingAnswerId) return
    const text = answerDrafts[clarId] || ''
    const file = answerFiles[clarId] || null
    setSubmittingAnswerId(clarId)
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.answerClarification(accessToken, effectiveProjectId, clarId, {
        answer_text: text,
        file,
      })
      setAnswerDrafts((prev) => ({ ...prev, [clarId]: '' }))
      setAnswerFiles((prev) => ({ ...prev, [clarId]: null }))
      setNoticeMsg(res.message || 'Answer submitted.')
      await reloadClarifications()
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to submit answer.')
    } finally {
      setSubmittingAnswerId('')
    }
  }

  const handleResolve = async (clarId) => {
    if (!effectiveProjectId || resolvingId) return
    setResolvingId(clarId)
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.resolveClarification(accessToken, effectiveProjectId, clarId)
      setNoticeMsg(res.message || 'Clarification marked resolved.')
      await reloadClarifications()
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to resolve clarification.')
    } finally {
      setResolvingId('')
    }
  }

  const handleDownloadSupporting = async (docId) => {
    if (downloadingDocId) return
    setDownloadingDocId(docId)
    try {
      const res = await authApi.getDocumentDownload(accessToken, effectiveProjectId, docId)
      if (res.download_url) {
        window.open(res.download_url, '_blank', 'noopener,noreferrer')
      }
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to open document.')
    } finally {
      setDownloadingDocId('')
    }
  }

  const isActiveProj = activeProject?.status === 'ACTIVE'

  return (
    <motion.section
      className={!lockedProject ? 'dash-panel proj-wrap' : 'proj-wrap'}
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      aria-labelledby="clarifications-heading"
    >
      {!lockedProject && (
        <div className="dash-panel__head">
          <div className="dash-panel__title-group">
            <span className="dash-panel__icon" aria-hidden="true">
              <HelpCircle size={20} />
            </span>
            <div>
              <h2 id="clarifications-heading" className="dash-panel__title">
                Clarifications
              </h2>
              <p className="dash-panel__subtitle">
                {isDeveloper
                  ? 'Review original client requirements, send clarification questions, ask follow-ups, and track answers.'
                  : 'Review developer questions, submit clear requirement answers, and attach supporting documents.'}
              </p>
            </div>
          </div>
          <span className="dash-planned-pill">AI Suggestions: Phase 5</span>
        </div>
      )}

      {!lockedProject && !loadingProjects && projects.length > 0 && (
        <div className="ws-selector-bar">
          <label htmlFor="clar-project-select" className="ws-selector-bar__label">
            Active Project
          </label>
          <select
            id="clar-project-select"
            className="dev-input ws-selector-bar__select"
            value={effectiveProjectId}
            onChange={(e) => {
              setErrorMsg('')
              setLoading(true)
              setSelectedId(e.target.value)
            }}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.status})
              </option>
            ))}
          </select>
        </div>
      )}

      {(projectsError || errorMsg) && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{errorMsg || projectsError}</span>
        </div>
      )}
      {noticeMsg && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{noticeMsg}</span>
        </div>
      )}
      {noticeMsg && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{noticeMsg}</span>
        </div>
      )}

      {projectsSchemaMissing || schemaMissing ? (
        <div className="dash-empty-box">
          <ShieldCheck size={24} aria-hidden="true" />
          <strong>Phase 4 Migration Required</strong>
          <p>Run the Phase 4 SQL migration in Supabase SQL Editor to enable clarifications.</p>
        </div>
      ) : loadingProjects ? (
        <div className="dash-loading-card" role="status">
          <Loader2 size={20} className="spin-icon" aria-hidden="true" />
          <span>Loading collaborative projects...</span>
        </div>
      ) : !activeProject ? (
        <div className="dash-empty-box">
          <HelpCircle size={26} aria-hidden="true" />
          <strong>No collaborative projects yet</strong>
          <p>
            {isDeveloper
              ? 'Accept an invitation from Incoming Invitations to open clarifications.'
              : 'Clarifications open once a developer accepts your ACTIVE project invitation.'}
          </p>
        </div>
      ) : (
        <>
          <div className="proj-detail-box">
            <h5>Original Request Summary — {activeProject.title}</h5>
            <p>{activeProject.description}</p>
          </div>

          {isDeveloper && (
            <div className="proj-planned-strip">
              <span>
                <strong>AI-Suggested Questions &amp; Conflict Detection:</strong> Developer-reviewed
                AI suggestions unlock in Phase 5.
              </span>
              <span className="dash-planned-pill">AI service coming soon</span>
            </div>
          )}

          {isDeveloper && isActiveProj && (
            <form className="ws-doc-upload-card" onSubmit={handleAskQuestion}>
              <div className="dash-panel__head" style={{ marginBottom: 0 }}>
                <strong style={{ color: 'var(--navy)' }}>
                  {followUpOf ? 'Draft Follow-Up Question' : 'Send Clarification Question to Client'}
                </strong>
                {followUpOf && (
                  <button
                    type="button"
                    className="proj-tab-btn"
                    onClick={() => setFollowUpOf('')}
                  >
                    Clear Follow-Up
                  </button>
                )}
              </div>
              <textarea
                rows={3}
                className="dev-input dev-textarea"
                placeholder="Ask a specific question about unclear scope, edge cases, integrations, or acceptance criteria..."
                value={questionText}
                onChange={(e) => setQuestionText(e.target.value)}
                maxLength={2000}
                disabled={submittingQuestion}
              />
              <input
                type="text"
                className="dev-input"
                placeholder="Optional context note referencing the client's original requirement..."
                value={contextNote}
                onChange={(e) => setContextNote(e.target.value)}
                maxLength={1500}
                disabled={submittingQuestion}
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button
                  type="submit"
                  className="btn-bubble btn-bubble--navy"
                  disabled={submittingQuestion || questionText.trim().length < 5}
                >
                  <Send size={14} aria-hidden="true" />
                  <span>{submittingQuestion ? 'Sending...' : 'Send Question'}</span>
                </button>
              </div>
            </form>
          )}

          {loading ? (
            <div className="dash-loading-card" role="status">
              <Loader2 size={20} className="spin-icon" aria-hidden="true" />
              <span>Loading clarification threads...</span>
            </div>
          ) : items.length === 0 ? (
            <div className="dash-empty-box">
              <HelpCircle size={24} aria-hidden="true" />
              <strong>No clarification questions yet</strong>
              <p>
                {isDeveloper
                  ? 'Ask your first clarification question above to remove requirement ambiguities.'
                  : 'Questions sent by your accepted developer will appear here.'}
              </p>
            </div>
          ) : (
            <div className="ws-clar-list">
              {items.map((clar) => (
                <article key={clar.id} className="ws-clar-card">
                  <div className="ws-clar-card__head">
                    <div>
                      <p className="ws-clar-question">{clar.question_text}</p>
                      <small style={{ color: 'var(--text-muted)' }}>
                        Asked by {clar.created_by_username} • {formatIst(clar.created_at)}
                        {clar.follow_up_of ? ' • Follow-up question' : ''}
                      </small>
                    </div>
                    <span
                      className={`proj-status-pill ${
                        clar.status === 'RESOLVED'
                          ? 'proj-status-pill--completed'
                          : clar.status === 'ANSWERED'
                            ? 'proj-status-pill--active'
                            : 'proj-status-pill--draft'
                      }`}
                    >
                      {clar.status}
                    </span>
                  </div>

                  {clar.context_note && (
                    <div className="proj-detail-box">
                      <h5>Context</h5>
                      <p>{clar.context_note}</p>
                    </div>
                  )}

                  {clar.answers?.length > 0 && (
                    <div className="ws-clar-answers">
                      {clar.answers.map((ans) => (
                        <div key={ans.id} className="ws-clar-answer-item">
                          <div className="ws-chat-msg__head">
                            <strong>{ans.answered_by_username} (Client)</strong>
                            <span>{formatIst(ans.created_at)}</span>
                          </div>
                          <p>{ans.answer_text}</p>
                          {ans.document && (
                            <div className="ws-chat-attachment" style={{ marginTop: 8 }}>
                              <span>
                                <Paperclip
                                  size={13}
                                  style={{ display: 'inline', marginRight: 5 }}
                                  aria-hidden="true"
                                />
                                {ans.document.file_name} ({formatBytes(ans.document.file_size)})
                              </span>
                              <button
                                type="button"
                                className="proj-tab-btn"
                                onClick={() => handleDownloadSupporting(ans.document.id)}
                                disabled={downloadingDocId === ans.document.id}
                              >
                                Download
                              </button>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {!isDeveloper && isActiveProj && clar.status !== 'RESOLVED' && (
                    <form
                      className="dev-form"
                      onSubmit={(e) => handleAnswer(clar.id, e)}
                      style={{ marginTop: 4 }}
                    >
                      <small style={{ color: 'var(--text-muted)' }}>
                        Note: Submitted answers and attached files may be processed by ClarifyAI&rsquo;s external Gemini AI service during re-analysis.
                      </small>
                      <textarea
                        rows={2}
                        className="dev-input dev-textarea"
                        placeholder="Write your clarification answer..."
                        value={answerDrafts[clar.id] || ''}
                        onChange={(e) =>
                          setAnswerDrafts((prev) => ({ ...prev, [clar.id]: e.target.value }))
                        }
                        maxLength={3000}
                        disabled={submittingAnswerId === clar.id}
                      />
                      <div className="ws-chat-composer__bar">
                        <label style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                          <Paperclip
                            size={13}
                            style={{ display: 'inline', marginRight: 4 }}
                            aria-hidden="true"
                          />
                          Optional supporting doc:{' '}
                          <input
                            type="file"
                            accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp"
                            onChange={(e) =>
                              setAnswerFiles((prev) => ({
                                ...prev,
                                [clar.id]: e.target.files?.[0] || null,
                              }))
                            }
                            disabled={submittingAnswerId === clar.id}
                          />
                        </label>
                        <button
                          type="submit"
                          className="btn-bubble btn-bubble--navy dev-card-btn"
                          disabled={
                            submittingAnswerId === clar.id ||
                            (answerDrafts[clar.id] || '').trim().length < 2
                          }
                        >
                          <Send size={14} aria-hidden="true" />
                          <span>
                            {submittingAnswerId === clar.id ? 'Submitting...' : 'Submit Answer'}
                          </span>
                        </button>
                      </div>
                    </form>
                  )}

                  {isDeveloper && isActiveProj && clar.status !== 'RESOLVED' && (
                    <div className="proj-inv-card__actions">
                      <button
                        type="button"
                        className="btn-bubble btn-bubble--outline dev-card-btn"
                        onClick={() => setFollowUpOf(clar.id)}
                      >
                        <CornerDownRight size={14} aria-hidden="true" />
                        <span>Ask Follow-Up</span>
                      </button>
                      <button
                        type="button"
                        className="proj-btn-success"
                        onClick={() => handleResolve(clar.id)}
                        disabled={resolvingId === clar.id}
                      >
                        <CheckCircle2 size={14} aria-hidden="true" />
                        <span>
                          {resolvingId === clar.id ? 'Resolving...' : 'Mark Resolved'}
                        </span>
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </motion.section>
  )
}

export function MessagesSection({ accessToken, role, lockedProject = null, onUpdated }) {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()
  const {
    projects,
    selectedId,
    setSelectedId,
    activeProject,
    loadingProjects,
    projectsSchemaMissing,
    projectsError,
  } = useCollaborativeProjects(accessToken, role, lockedProject)

  const [messages, setMessages] = useState([])
  const [canSend, setCanSend] = useState(false)
  const [loading, setLoading] = useState(() => Boolean(lockedProject?.id))
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [body, setBody] = useState('')
  const [file, setFile] = useState(null)
  const [sending, setSending] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(null)
  const [downloadingId, setDownloadingId] = useState('')
  const msgFileInputRef = useRef(null)
  const sendLockRef = useRef(false)

  const effectiveProjectId = lockedProject?.id || selectedId

  useEffect(() => {
    if (!effectiveProjectId) return undefined
    let active = true
    authApi
      .listMessages(accessToken, effectiveProjectId)
      .then((res) => {
        if (!active) return
        setMessages(res.messages || [])
        setCanSend(Boolean(res.can_send))
        setSchemaMissing(res.schema_ready === false)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load project chat.')
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, effectiveProjectId])

  const handleSend = async (e) => {
    e.preventDefault()
    if (!effectiveProjectId || sending || sendLockRef.current || (!body.trim() && !file)) return
    sendLockRef.current = true
    triggerBurst(e)
    setSending(true)
    if (file) setUploadProgress(0)
    setErrorMsg('')
    try {
      await authApi.sendMessage(
        accessToken,
        effectiveProjectId,
        { body: body.trim(), file },
        file ? (pct) => setUploadProgress(pct) : undefined,
      )
      setBody('')
      setFile(null)
      if (msgFileInputRef.current) msgFileInputRef.current.value = ''
      const res = await authApi.listMessages(accessToken, effectiveProjectId)
      setMessages(res.messages || [])
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to send message.')
    } finally {
      sendLockRef.current = false
      setSending(false)
      setUploadProgress(null)
    }
  }

  const handleDownloadAttachment = async (docId) => {
    if (downloadingId) return
    setDownloadingId(docId)
    try {
      const res = await authApi.getDocumentDownload(accessToken, effectiveProjectId, docId)
      if (res.download_url) {
        window.open(res.download_url, '_blank', 'noopener,noreferrer')
      }
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to open attachment.')
    } finally {
      setDownloadingId('')
    }
  }

  return (
    <motion.section
      className={!lockedProject ? 'dash-panel proj-wrap' : 'proj-wrap'}
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      aria-labelledby="messages-heading"
    >
      {!lockedProject && (
        <div className="dash-panel__head">
          <div className="dash-panel__title-group">
            <span className="dash-panel__icon" aria-hidden="true">
              <MessageSquare size={20} />
            </span>
            <div>
              <h2 id="messages-heading" className="dash-panel__title">
                Project Messages
              </h2>
              <p className="dash-panel__subtitle">
                Unified client–developer project chat supporting text messages and permitted PDF or
                document attachments.
              </p>
            </div>
          </div>
          <span className="dash-role-pill">Encrypted Transit &amp; Private Storage</span>
        </div>
      )}

      {!lockedProject && !loadingProjects && projects.length > 0 && (
        <div className="ws-selector-bar">
          <label htmlFor="msg-project-select" className="ws-selector-bar__label">
            Project Chat
          </label>
          <select
            id="msg-project-select"
            className="dev-input ws-selector-bar__select"
            value={effectiveProjectId}
            onChange={(e) => {
              setErrorMsg('')
              setLoading(true)
              setSelectedId(e.target.value)
            }}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} — {role === 'client' ? p.assigned_developer?.username : p.client?.username}
              </option>
            ))}
          </select>
        </div>
      )}

      {(projectsError || errorMsg) && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{errorMsg || projectsError}</span>
        </div>
      )}

      {projectsSchemaMissing || schemaMissing ? (
        <div className="dash-empty-box">
          <ShieldCheck size={24} aria-hidden="true" />
          <strong>Phase 4 Migration Required</strong>
          <p>Run the Phase 4 SQL migration in Supabase SQL Editor to enable project chat.</p>
        </div>
      ) : loadingProjects ? (
        <div className="dash-loading-card" role="status">
          <Loader2 size={20} className="spin-icon" aria-hidden="true" />
          <span>Loading project chat rooms...</span>
        </div>
      ) : !activeProject ? (
        <div className="dash-empty-box">
          <MessageSquare size={26} aria-hidden="true" />
          <strong>No active project chats yet</strong>
          <p>Project chat opens as soon as a developer accepts an invitation.</p>
        </div>
      ) : (
        <div className="ws-chat-shell">
          <div className="ws-chat-thread" aria-live="polite">
            {loading ? (
              <div className="dash-loading-card">
                <Loader2 size={20} className="spin-icon" aria-hidden="true" />
                <span>Loading messages...</span>
              </div>
            ) : messages.length === 0 ? (
              <div className="dash-empty-box" style={{ background: '#ffffff' }}>
                <MessageSquare size={24} aria-hidden="true" />
                <strong>No messages yet</strong>
                <p>Start collaborating by sending a message or attaching a requirement document.</p>
              </div>
            ) : (
              messages.map((m) => {
                const isMine = m.sender_role === role
                return (
                  <div
                    key={m.id}
                    className={`ws-chat-msg ${isMine ? 'ws-chat-msg--mine' : ''}`}
                  >
                    <div className="ws-chat-msg__head">
                      <strong>
                        {m.sender_username} ({(m.sender_role || '').toUpperCase()})
                      </strong>
                      <span>{formatIst(m.created_at)}</span>
                    </div>
                    {m.body && <p className="ws-chat-msg__body">{m.body}</p>}
                    {m.summary_highlights && (
                      <div className="ws-chat-highlights">
                        <strong>
                          {m.message_type === 'FINAL_BRIEF'
                            ? `Final Project Brief v${m.report_version || ''}`
                            : `AI Analysis Highlights (v${m.report_version || ''})`}
                        </strong>
                        {m.summary_highlights.generated_at_ist && (
                          <small>Approved: {m.summary_highlights.generated_at_ist}</small>
                        )}
                        {m.summary_highlights.unreadable_documents_count > 0 && (
                          <small>
                            Note: {m.summary_highlights.unreadable_documents_count} attached file(s)
                            could not be read by AI and need manual review.
                          </small>
                        )}
                      </div>
                    )}
                    {m.report_version && !m.summary_highlights && (
                      <div className="proj-completion-flag">
                        <span>Report Version v{m.report_version}</span>
                      </div>
                    )}
                    {m.attachment && (
                      <div className="ws-chat-attachment">
                        <span>
                          <Paperclip
                            size={14}
                            style={{ display: 'inline', marginRight: 5 }}
                            aria-hidden="true"
                          />
                          {m.attachment.file_name} ({formatBytes(m.attachment.file_size)})
                        </span>
                        <button
                          type="button"
                          className="btn-bubble btn-bubble--outline dev-card-btn"
                          style={{ padding: '5px 12px' }}
                          onClick={() => handleDownloadAttachment(m.attachment.id)}
                          disabled={downloadingId === m.attachment.id}
                        >
                          <Download size={13} aria-hidden="true" />
                          <span>
                            {downloadingId === m.attachment.id ? 'Opening...' : 'Preview / Download'}
                          </span>
                        </button>
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>

          {canSend ? (
            <form className="ws-chat-composer" onSubmit={handleSend}>
              <textarea
                rows={2}
                className="dev-input dev-textarea"
                placeholder="Write a message to your project partner..."
                value={body}
                onChange={(e) => setBody(e.target.value)}
                maxLength={4000}
                disabled={sending}
              />
              <div className="ws-chat-composer__bar">
                <label style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  <Paperclip
                    size={14}
                    style={{ display: 'inline', marginRight: 4 }}
                    aria-hidden="true"
                  />
                  Attach PDF/Doc/Image (max 10 MB):{' '}
                  <input
                    ref={msgFileInputRef}
                    type="file"
                    accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                    disabled={sending}
                  />
                </label>
                <button
                  type="submit"
                  className="btn-bubble btn-bubble--navy btn-sparkle-host"
                  disabled={sending || (!body.trim() && !file)}
                >
                  <SparkleEffect bursts={bursts} />
                  <Sparkles size={15} aria-hidden="true" />
                  <span>{sending ? 'Sending...' : 'Send Message'}</span>
                </button>
              </div>
              {uploadProgress !== null && (
                <div className="ws-upload-progress" role="status" aria-live="polite">
                  <div className="ws-upload-progress__meta">
                    <span>Uploading chat attachment...</span>
                    <strong>{uploadProgress}%</strong>
                  </div>
                  <div className="ws-upload-progress__track">
                    <div
                      className="ws-upload-progress__bar"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                </div>
              )}
            </form>
          ) : (
            <div className="proj-planned-strip">
              <span>
                Project status is <strong>{activeProject.status}</strong>. Message history remains
                available in read-only mode.
              </span>
            </div>
          )}
        </div>
      )}
    </motion.section>
  )
}

export function BriefsSection({ accessToken, role, lockedProject = null, onUpdated }) {
  const shouldReduceMotion = useReducedMotion()
  const {
    projects,
    selectedId,
    setSelectedId,
    activeProject,
    loadingProjects,
    projectsSchemaMissing,
    projectsError,
  } = useCollaborativeProjects(accessToken, role, lockedProject)

  const [briefsData, setBriefsData] = useState(null)
  const [loading, setLoading] = useState(() => Boolean(lockedProject?.id))
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [noticeMsg, setNoticeMsg] = useState('')
  const [downloadingId, setDownloadingId] = useState('')
  const [expandedVersionId, setExpandedVersionId] = useState('')
  const [acceptedSuggestionsByVer, setAcceptedSuggestionsByVer] = useState({})
  const [changeNoteByVer, setChangeNoteByVer] = useState({})
  const [actionBusy, setActionBusy] = useState('')

  const effectiveProjectId = lockedProject?.id || selectedId

  useEffect(() => {
    if (!effectiveProjectId) return undefined
    let active = true
    authApi
      .getProjectBriefs(accessToken, effectiveProjectId)
      .then((res) => {
        if (!active) return
        setBriefsData(res)
        setSchemaMissing(res.schema_ready === false)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load project briefs.')
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, effectiveProjectId])

  const reloadBriefs = async () => {
    if (!effectiveProjectId) return
    const res = await authApi.getProjectBriefs(accessToken, effectiveProjectId)
    setBriefsData(res)
  }

  const handleConfirmBrief = async (ver) => {
    if (!effectiveProjectId || actionBusy) return
    setActionBusy(`confirm:${ver.id}`)
    setErrorMsg('')
    setNoticeMsg('')
    const chosenMap = acceptedSuggestionsByVer[ver.id] || {}
    const accepted = Object.entries(chosenMap)
      .filter(([, checked]) => checked)
      .map(([text]) => text)
    try {
      const res = await authApi.confirmBriefVersion(accessToken, effectiveProjectId, ver.id, accepted)
      setNoticeMsg(res.message || 'Requirements confirmed.')
      await reloadBriefs()
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to confirm requirements.')
    } finally {
      setActionBusy('')
    }
  }

  const handleRequestChanges = async (ver) => {
    if (!effectiveProjectId || actionBusy) return
    const note = (changeNoteByVer[ver.id] || '').trim()
    if (note.length < 5) {
      setErrorMsg('Please describe the requested changes (at least 5 characters).')
      return
    }
    setActionBusy(`changes:${ver.id}`)
    setErrorMsg('')
    setNoticeMsg('')
    try {
      const res = await authApi.requestBriefChanges(accessToken, effectiveProjectId, ver.id, note)
      setChangeNoteByVer((prev) => ({ ...prev, [ver.id]: '' }))
      setNoticeMsg(res.message || 'Change request sent to developer.')
      await reloadBriefs()
      onUpdated?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to submit change request.')
    } finally {
      setActionBusy('')
    }
  }

  const handleDownloadVersionDoc = async (docId) => {
    if (downloadingId || !docId) return
    setDownloadingId(docId)
    try {
      const res = await authApi.getDocumentDownload(accessToken, effectiveProjectId, docId)
      if (res.download_url) {
        window.open(res.download_url, '_blank', 'noopener,noreferrer')
      }
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to download brief PDF.')
    } finally {
      setDownloadingId('')
    }
  }

  const extractBriefItems = (sc = {}) => {
    const keys = [
      ['confirmed_objectives', 'Confirmed Objectives'],
      ['final_functional_requirements', 'Final Functional Requirements'],
      ['final_non_functional_requirements', 'Final Non-Functional Requirements'],
      ['agreed_features', 'Agreed Features'],
      ['scope_and_exclusions', 'Scope & Exclusions'],
      ['remaining_assumptions', 'Remaining Assumptions'],
      ['main_objectives', 'Main Objectives'],
      ['functional_requirements', 'Functional Requirements'],
      ['expected_features', 'Expected Features'],
      ['assumptions_and_confirmations', 'Assumptions'],
    ]
    const confirmed = []
    const suggestions = []
    keys.forEach(([k, label]) => {
      ;(sc[k] || []).forEach((item) => {
        if (item.classification === 'CLIENT_CONFIRMED') {
          confirmed.push({ ...item, section: label })
        } else {
          suggestions.push({ ...item, section: label })
        }
      })
    })
    return { confirmed, suggestions }
  }

  return (
    <motion.section
      className={!lockedProject ? 'dash-panel proj-wrap' : 'proj-wrap'}
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.3 }}
      aria-labelledby="briefs-heading"
    >
      {!lockedProject && (
        <div className="dash-panel__head">
          <div className="dash-panel__title-group">
            <span className="dash-panel__icon" aria-hidden="true">
              <FileCheck2 size={20} />
            </span>
            <div>
              <h2 id="briefs-heading" className="dash-panel__title">
                Project Briefs &amp; Documents
              </h2>
              <p className="dash-panel__subtitle">
                Immutable version-locked repository for approved AI reports, final project briefs,
                client confirmations, and private project documents.
              </p>
            </div>
          </div>
          <span className="dash-role-pill">
            {briefsData?.brief?.status ? `Status: ${briefsData.brief.status}` : 'Versioned PDFs'}
          </span>
        </div>
      )}

      {!lockedProject && !loadingProjects && projects.length > 0 && (
        <div className="ws-selector-bar">
          <label htmlFor="brief-project-select" className="ws-selector-bar__label">
            Select Project
          </label>
          <select
            id="brief-project-select"
            className="dev-input ws-selector-bar__select"
            value={effectiveProjectId}
            onChange={(e) => {
              setErrorMsg('')
              setLoading(true)
              setSelectedId(e.target.value)
            }}
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title} ({p.status})
              </option>
            ))}
          </select>
        </div>
      )}

      {(projectsError || errorMsg) && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{errorMsg || projectsError}</span>
        </div>
      )}
      {noticeMsg && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{noticeMsg}</span>
        </div>
      )}

      {projectsSchemaMissing || schemaMissing ? (
        <div className="dash-empty-box">
          <ShieldCheck size={24} aria-hidden="true" />
          <strong>Phase 4 Migration Required</strong>
          <p>Run the Phase 4 SQL migration to initialize versioned project briefs and documents.</p>
        </div>
      ) : loadingProjects ? (
        <div className="dash-loading-card" role="status">
          <Loader2 size={20} className="spin-icon" aria-hidden="true" />
          <span>Loading collaborative projects...</span>
        </div>
      ) : !activeProject ? (
        <div className="dash-empty-box">
          <FileCheck2 size={26} aria-hidden="true" />
          <strong>No project briefs yet</strong>
          <p>Project briefs and shared documents appear once collaboration begins on a project.</p>
        </div>
      ) : (
        <>
          <div className="ws-doc-list">
            <h4 style={{ margin: '4px 0', color: 'var(--navy)' }}>
              Approved Briefs &amp; Report Versions
            </h4>
            {loading ? (
              <div className="dash-loading-card">
                <Loader2 size={20} className="spin-icon" aria-hidden="true" />
                <span>Checking version history...</span>
              </div>
            ) : (briefsData?.versions || []).length === 0 ? (
              <div className="dash-empty-box">
                <BrainCircuit size={24} aria-hidden="true" />
                <strong>No published reports or final briefs yet</strong>
                <p>
                  {briefsData?.ai_status?.message ||
                    'Approved analysis PDFs and final briefs will appear here once shared by your developer.'}
                </p>
              </div>
            ) : (
              briefsData.versions.map((ver) => {
                const isExpanded = expandedVersionId === ver.id
                const { confirmed, suggestions } = extractBriefItems(ver.structured_content)
                const isFinalAndUnconfirmed =
                  role === 'client' &&
                  ver.kind === 'FINAL_BRIEF' &&
                  !ver.client_confirmed_at
                return (
                  <div key={ver.id} className="ws-brief-card">
                    <div style={{ flex: 1, minWidth: 230 }}>
                      <div className="dev-modal-badges" style={{ marginBottom: 6 }}>
                        <span className="dash-role-pill dash-role-pill--sm">
                          v{ver.version_number}
                        </span>
                        <span className="dev-chip dev-chip--orange">{ver.kind}</span>
                        {ver.client_confirmed_at && (
                          <span className="ai-badge-confirmed">Requirements Confirmed</span>
                        )}
                      </div>
                      <strong style={{ color: 'var(--navy)' }}>{ver.title}</strong>
                      {ver.summary && <p className="dev-hint">{ver.summary}</p>}
                      <small style={{ color: 'var(--text-muted)' }}>
                        Published: {formatIst(ver.approved_at || ver.created_at)}
                        {ver.client_confirmed_at
                          ? ` • Confirmed: ${formatIst(ver.client_confirmed_at)}`
                          : ''}
                      </small>
                      {ver.client_change_note && (
                        <div className="proj-completion-flag" style={{ marginTop: 8 }}>
                          <span>Client Change Request: {ver.client_change_note}</span>
                        </div>
                      )}
                    </div>

                    <div className="ai-actions-bar">
                      <button
                        type="button"
                        className="proj-tab-btn"
                        onClick={() => setExpandedVersionId(isExpanded ? '' : ver.id)}
                      >
                        {isExpanded ? 'Hide Details' : 'Review Contents'}
                      </button>
                      {ver.document_id && (
                        <button
                          type="button"
                          className="btn-bubble btn-bubble--outline dev-card-btn"
                          onClick={() => handleDownloadVersionDoc(ver.document_id)}
                          disabled={downloadingId === ver.document_id}
                        >
                          <Download size={14} aria-hidden="true" />
                          <span>Download PDF</span>
                        </button>
                      )}
                    </div>

                    {isExpanded && (
                      <div className="ai-brief-expand">
                        {ver.structured_content?.project_overview && (
                          <div className="proj-detail-box">
                            <h5>Project Overview</h5>
                            <p>{ver.structured_content.project_overview}</p>
                          </div>
                        )}

                        {confirmed.length > 0 && (
                          <div>
                            <h5 style={{ margin: '0 0 6px', color: 'var(--navy)' }}>
                              Client Confirmed Requirements
                            </h5>
                            <div className="ai-classified-list">
                              {confirmed.map((c, idx) => (
                                <div key={idx} className="ai-classified-item">
                                  <div className="ai-classified-item__top">
                                    <strong>{c.text}</strong>
                                    <span className="ai-badge-confirmed">Client confirmed</span>
                                  </div>
                                  {c.evidence && (
                                    <p className="ai-evidence-quote">
                                      Evidence: &ldquo;{c.evidence}&rdquo;
                                    </p>
                                  )}
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {suggestions.length > 0 && (
                          <div>
                            <h5 style={{ margin: '0 0 6px', color: 'var(--navy)' }}>
                              AI Suggestions (Remain optional unless accepted by client)
                            </h5>
                            <div className="ai-classified-list">
                              {suggestions.map((s, idx) => {
                                const checked = Boolean(
                                  (acceptedSuggestionsByVer[ver.id] || {})[s.text],
                                )
                                return (
                                  <div key={idx} className="ai-classified-item">
                                    <div className="ai-classified-item__top">
                                      {isFinalAndUnconfirmed ? (
                                        <label
                                          style={{
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: 8,
                                            flex: 1,
                                            color: 'var(--navy)',
                                            fontWeight: 700,
                                          }}
                                        >
                                          <input
                                            type="checkbox"
                                            checked={checked}
                                            onChange={(e) =>
                                              setAcceptedSuggestionsByVer((prev) => ({
                                                ...prev,
                                                [ver.id]: {
                                                  ...(prev[ver.id] || {}),
                                                  [s.text]: e.target.checked,
                                                },
                                              }))
                                            }
                                          />
                                          <span>Accept into scope: {s.text}</span>
                                        </label>
                                      ) : (
                                        <strong>{s.text}</strong>
                                      )}
                                      <span className="ai-badge-suggestion">AI suggestion</span>
                                    </div>
                                  </div>
                                )
                              })}
                            </div>
                          </div>
                        )}

                        {isFinalAndUnconfirmed && (
                          <div className="ws-doc-upload-card">
                            <div className="ai-confirm-actions">
                              <button
                                type="button"
                                className="proj-btn-success"
                                onClick={() => handleConfirmBrief(ver)}
                                disabled={Boolean(actionBusy)}
                              >
                                <CheckCircle2 size={15} aria-hidden="true" />
                                <span>
                                  {actionBusy === `confirm:${ver.id}`
                                    ? 'Confirming...'
                                    : 'Confirm Requirements'}
                                </span>
                              </button>
                            </div>

                            <div className="dev-field" style={{ marginTop: 6 }}>
                              <label htmlFor={`chg-${ver.id}`} className="dev-label">
                                Or Request Changes (Creates a new version without overwriting v
                                {ver.version_number})
                              </label>
                              <textarea
                                id={`chg-${ver.id}`}
                                rows={2}
                                className="dev-input dev-textarea"
                                placeholder="Describe any scope edits or adjustments needed before confirming..."
                                value={changeNoteByVer[ver.id] || ''}
                                onChange={(e) =>
                                  setChangeNoteByVer((prev) => ({
                                    ...prev,
                                    [ver.id]: e.target.value,
                                  }))
                                }
                                maxLength={2000}
                              />
                            </div>
                            <div>
                              <button
                                type="button"
                                className="proj-btn-danger"
                                onClick={() => handleRequestChanges(ver)}
                                disabled={Boolean(actionBusy)}
                              >
                                <span>
                                  {actionBusy === `changes:${ver.id}`
                                    ? 'Submitting...'
                                    : 'Request Changes'}
                                </span>
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>

          <div style={{ marginTop: 8 }}>
            <h4 style={{ margin: '0 0 10px', color: 'var(--navy)' }}>
              Shared Project Documents
            </h4>
            <ProjectDocumentsWidget
              key={effectiveProjectId}
              accessToken={accessToken}
              projectId={effectiveProjectId}
              canUpload={activeProject.status === 'ACTIVE'}
              onUpdated={onUpdated}
            />
          </div>
        </>
      )}
    </motion.section>
  )
}

export function SharedWorkspaceModal({ accessToken, role, projectId, onClose, onUpdated }) {
  const [subTab, setSubTab] = useState('overview')
  const [workspace, setWorkspace] = useState(null)
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')

  useEffect(() => {
    let active = true
    authApi
      .getProjectWorkspace(accessToken, projectId)
      .then((res) => {
        if (!active) return
        setWorkspace(res)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        setErrorMsg(err?.message || 'Unable to load project workspace.')
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, projectId])

  const refreshWorkspace = () => {
    authApi.getProjectWorkspace(accessToken, projectId).then(setWorkspace).catch(() => {})
    onUpdated?.()
  }

  const project = workspace?.project
  const collaborationOpen = workspace?.collaboration_open

  return (
    <div
      className="dev-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="shared-ws-title"
      onClick={onClose}
    >
      <div
        className="dev-modal-card"
        style={{ maxWidth: 920 }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="dev-modal-head">
          <div>
            <h3 id="shared-ws-title" className="dev-modal-title">
              {project ? `${project.title} — Shared Workspace` : 'Shared Project Workspace'}
            </h3>
            {project && (
              <div className="dev-modal-badges" style={{ marginTop: 6 }}>
                <span className={`proj-status-pill proj-status-pill--${project.status.toLowerCase()}`}>
                  {project.status}
                </span>
                <span className="dev-chip dev-chip--orange">{project.category || 'General'}</span>
                <span className="dev-chip dev-chip--blue">
                  Client: {project.client?.username}
                </span>
                <span className="dev-chip">
                  Developer: {project.assigned_developer?.username || 'Awaiting Acceptance'}
                </span>
              </div>
            )}
          </div>
          <button
            type="button"
            className="dash-icon-btn"
            onClick={onClose}
            aria-label="Close workspace"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div className="dev-modal-body">
          {loading ? (
            <div className="dash-loading-card">
              <Loader2 size={22} className="spin-icon" aria-hidden="true" />
              <span>Loading shared project workspace...</span>
            </div>
          ) : errorMsg ? (
            <div className="auth-alert auth-alert--error" role="alert">
              <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          ) : (
            <>
              <div className="ws-subtabs" role="tablist" aria-label="Workspace sections">
                {[
                  { id: 'overview', label: 'Overview & Requirements' },
                  { id: 'documents', label: 'Documents' },
                  { id: 'clarifications', label: 'Clarifications' },
                  { id: 'messages', label: 'Messages' },
                  { id: 'briefs', label: 'Briefs & Reports' },
                  { id: 'history', label: 'Status History' },
                ].map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    role="tab"
                    aria-selected={subTab === t.id}
                    className={`proj-tab-btn ${subTab === t.id ? 'proj-tab-btn--active' : ''}`}
                    onClick={() => setSubTab(t.id)}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              {subTab === 'overview' && project && (
                <div className="proj-wrap">
                  <div className="proj-detail-grid">
                    <div className="proj-detail-box">
                      <h5>Original Request Description</h5>
                      <p>{project.description}</p>
                    </div>
                    <div className="proj-detail-box">
                      <h5>Objectives</h5>
                      <p>{project.objectives || 'Not specified'}</p>
                    </div>
                    <div className="proj-detail-box">
                      <h5>Expected Features</h5>
                      <p>{project.expected_features || 'Not specified'}</p>
                    </div>
                    <div className="proj-detail-box">
                      <h5>Scope Metadata</h5>
                      <p>
                        Audience: {project.target_audience || '—'}
                        {'\n'}Budget: {project.optional_budget || '—'}
                        {'\n'}Expected Date: {project.expected_completion_date || '—'}
                      </p>
                    </div>
                  </div>
                  {role === 'developer' && project.client_profile && (
                    <ClientProfileInfoBlock
                      clientProfile={project.client_profile}
                      heading="Client Contact & Profile Information"
                    />
                  )}
                  <div className="proj-planned-strip">
                    <span>
                      <strong>AI Requirement Analysis:</strong>{' '}
                      {workspace?.ai_status?.message || 'Gemini AI Integration Active'}
                    </span>
                    <span className="dash-role-pill dash-role-pill--sm">
                      {workspace?.ai_status?.status || 'Ready'}
                    </span>
                  </div>
                </div>
              )}

              {subTab === 'documents' && project && (
                <ProjectDocumentsWidget
                  accessToken={accessToken}
                  projectId={project.id}
                  canUpload={project.status === 'DRAFT' || project.status === 'ACTIVE'}
                  onUpdated={refreshWorkspace}
                />
              )}

              {subTab === 'clarifications' && project && (
                collaborationOpen ? (
                  <ClarificationsSection
                    accessToken={accessToken}
                    role={role}
                    lockedProject={project}
                    onUpdated={refreshWorkspace}
                  />
                ) : (
                  <div className="dash-empty-box">
                    <Info size={24} aria-hidden="true" />
                    <strong>Waiting for Accepted Developer</strong>
                    <p>Publish this project as ACTIVE and accept a developer invitation to unlock clarifications.</p>
                  </div>
                )
              )}

              {subTab === 'messages' && project && (
                collaborationOpen ? (
                  <MessagesSection
                    accessToken={accessToken}
                    role={role}
                    lockedProject={project}
                    onUpdated={refreshWorkspace}
                  />
                ) : (
                  <div className="dash-empty-box">
                    <Info size={24} aria-hidden="true" />
                    <strong>Waiting for Accepted Developer</strong>
                    <p>Project chat opens as soon as a developer accepts your ACTIVE project invitation.</p>
                  </div>
                )
              )}

              {subTab === 'briefs' && project && (
                collaborationOpen ? (
                  <BriefsSection
                    accessToken={accessToken}
                    role={role}
                    lockedProject={project}
                    onUpdated={refreshWorkspace}
                  />
                ) : (
                  <div className="dash-empty-box">
                    <Info size={24} aria-hidden="true" />
                    <strong>Waiting for Accepted Developer</strong>
                    <p>Approved reports and final project briefs will appear here once collaboration begins.</p>
                  </div>
                )
              )}

              {subTab === 'history' && project && (
                <div className="proj-history-list">
                  <h4 style={{ margin: '0 0 4px', color: 'var(--navy)' }}>
                    <History
                      size={15}
                      style={{ display: 'inline', marginRight: 6, verticalAlign: '-2px' }}
                      aria-hidden="true"
                    />
                    Activity Timeline &amp; Status History
                  </h4>
                  {project.status_history?.length > 0 ? (
                    project.status_history.map((h) => (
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
                            style={{ display: 'inline', marginRight: 4 }}
                            aria-hidden="true"
                          />
                          {formatIst(h.created_at)}
                        </span>
                      </div>
                    ))
                  ) : (
                    <p className="dev-hint">No status history recorded yet.</p>
                  )}
                </div>
              )}
            </>
          )}
        </div>

        <div className="dev-modal-foot">
          <button type="button" className="btn-bubble btn-bubble--outline" onClick={onClose}>
            Close Workspace
          </button>
        </div>
      </div>
    </div>
  )
}

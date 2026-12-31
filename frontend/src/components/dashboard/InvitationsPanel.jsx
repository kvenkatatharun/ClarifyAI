import { useCallback, useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  CheckCircle2,
  Clock3,
  Inbox,
  Loader2,
  Send,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react'
import { SparkleEffect } from '../SparkleEffect'
import { ApiError, authApi } from '../../services/api'
import { useSparkleBursts } from '../../shared/useSparkleBursts'
import { ClientProfileInfoBlock } from './ClientProfileInfoBlock'
import './ProjectsPanels.css'

const STATUS_TABS = ['', 'PENDING', 'ACCEPTED', 'DECLINED', 'EXPIRED']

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

export function InvitationsPanel({ role = 'client', accessToken, onInvitationsChanged }) {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()
  const isDeveloper = role === 'developer'

  const [invitations, setInvitations] = useState([])
  const [statusFilter, setStatusFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [noticeMsg, setNoticeMsg] = useState('')
  const [actionBusyId, setActionBusyId] = useState('')

  const fetchInvitations = useCallback(
    () =>
      authApi
        .listInvitations(accessToken, statusFilter ? { status: statusFilter } : {})
        .then((res) => {
          setInvitations(res.invitations || [])
          setSchemaMissing(res.schema_ready === false)
          setLoading(false)
        })
        .catch((err) => {
          if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
            setSchemaMissing(true)
          }
          setErrorMsg(err?.message || 'Unable to load invitations.')
          setLoading(false)
        }),
    [accessToken, statusFilter],
  )

  useEffect(() => {
    let active = true
    authApi
      .listInvitations(accessToken, statusFilter ? { status: statusFilter } : {})
      .then((res) => {
        if (!active) return
        setInvitations(res.invitations || [])
        setSchemaMissing(res.schema_ready === false)
        setLoading(false)
      })
      .catch((err) => {
        if (!active) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load invitations.')
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [accessToken, statusFilter])

  const handleRespond = async (invId, action, event) => {
    if (actionBusyId) return
    if (action === 'accept' && event) {
      triggerBurst(event)
    }
    setActionBusyId(`${invId}:${action}`)
    setErrorMsg('')
    setNoticeMsg('')

    try {
      const res =
        action === 'accept'
          ? await authApi.acceptInvitation(accessToken, invId)
          : await authApi.declineInvitation(accessToken, invId)

      setNoticeMsg(
        res.warning ? `${res.message} (${res.warning})` : res.message || 'Invitation updated.',
      )
      setLoading(true)
      await fetchInvitations()
      onInvitationsChanged?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to respond to invitation.')
      setLoading(true)
      await fetchInvitations()
    } finally {
      setActionBusyId('')
    }
  }

  return (
    <motion.section
      className="dash-panel proj-wrap"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="invitations-panel-heading"
    >
      <div className="dash-panel__head">
        <div className="dash-panel__title-group">
          <span className="dash-panel__icon" aria-hidden="true">
            {isDeveloper ? <Inbox size={20} /> : <Send size={20} />}
          </span>
          <div>
            <h2 id="invitations-panel-heading" className="dash-panel__title">
              {isDeveloper ? 'Incoming Invitations' : 'Invited Developers'}
            </h2>
            <p className="dash-panel__subtitle">
              {isDeveloper
                ? 'Review project requests sent to you. Accepting assigns you exclusively to the project.'
                : 'Track PENDING, ACCEPTED, DECLINED, and 7-day EXPIRED developer invitations.'}
            </p>
          </div>
        </div>
        <span className="dash-role-pill">{invitations.length} Shown</span>
      </div>

      <div className="proj-status-tabs" role="tablist" aria-label="Filter invitations by status">
        {STATUS_TABS.map((tab) => (
          <button
            key={tab || 'ALL'}
            type="button"
            role="tab"
            aria-selected={statusFilter === tab}
            className={`proj-tab-btn ${statusFilter === tab ? 'proj-tab-btn--active' : ''}`}
            onClick={() => {
              if (statusFilter !== tab) {
                setErrorMsg('')
                setLoading(true)
                setStatusFilter(tab)
              }
            }}
          >
            {tab || 'All'}
          </button>
        ))}
      </div>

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
          <strong>Phase 3 Database Migration Required</strong>
          <p>
            Run the Phase 3 SQL migration in Supabase SQL Editor, then refresh to manage project
            invitations.
          </p>
        </div>
      ) : loading ? (
        <div className="dash-loading-card" role="status" aria-live="polite">
          <Loader2 size={22} className="spin-icon" aria-hidden="true" />
          <span>Loading invitations from ClarifyAI...</span>
        </div>
      ) : invitations.length === 0 ? (
        <div className="dash-empty-box">
          {isDeveloper ? <Inbox size={26} aria-hidden="true" /> : <Send size={26} aria-hidden="true" />}
          <strong>No invitations yet</strong>
          <p>
            {isDeveloper
              ? 'When clients invite you to an ACTIVE project from Find Developers, invitations will appear here.'
              : 'Use Find Developers to invite a listed developer to one of your ACTIVE projects.'}
          </p>
        </div>
      ) : (
        <div className="proj-inv-list">
          {invitations.map((inv) => {
            const counterpartName = isDeveloper
              ? inv.client?.username || 'Client'
              : inv.developer?.username || 'Developer'
            const isPending = inv.status === 'PENDING'
            const projHasDev = inv.project?.has_accepted_developer
            const busyHere = actionBusyId.startsWith(`${inv.id}:`)

            return (
              <article key={inv.id} className="proj-inv-card">
                <div className="proj-inv-card__head">
                  <div className="proj-inv-card__identity">
                    <span className="dev-avatar-circle dev-avatar-circle--sm" aria-hidden="true">
                      {counterpartName.slice(0, 1).toUpperCase()}
                    </span>
                    <div>
                      <h3 className="proj-card__title">{inv.project?.title || 'Untitled Project'}</h3>
                      <span className="proj-card__category">
                        {isDeveloper ? `Client: ${counterpartName}` : `Developer: ${counterpartName}`}
                        {inv.project?.category ? ` • ${inv.project.category}` : ''}
                      </span>
                    </div>
                  </div>
                  <span className={`proj-status-pill proj-status-pill--${inv.status.toLowerCase()}`}>
                    {inv.status}
                  </span>
                </div>

                {isDeveloper && inv.project?.description && (
                  <p className="proj-card__desc">{inv.project.description}</p>
                )}

                {inv.invitation_message && (
                  <div className="proj-detail-box">
                    <h5>Invitation Message</h5>
                    <p>{inv.invitation_message}</p>
                  </div>
                )}

                {isDeveloper && inv.client_profile && (
                  <ClientProfileInfoBlock
                    clientProfile={inv.client_profile}
                    heading="Client Profile Information"
                  />
                )}

                <div className="proj-meta-list">
                  <div className="proj-meta-item">
                    <span>Invited Date (IST)</span>
                    <strong>{formatIst(inv.created_at)}</strong>
                  </div>
                  <div className="proj-meta-item">
                    <span>Expiry Date (7 Days)</span>
                    <strong>{formatIst(inv.expires_at)}</strong>
                  </div>
                </div>

                {isDeveloper && isPending && (
                  <div className="proj-inv-card__actions">
                    {projHasDev || inv.project?.status !== 'ACTIVE' ? (
                      <span className="proj-completion-flag">
                        <Clock3 size={14} aria-hidden="true" />
                        <span>
                          {projHasDev
                            ? 'Project already assigned to a developer.'
                            : `Project is currently ${inv.project?.status}.`}
                        </span>
                      </span>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="btn-bubble btn-bubble--navy btn-sparkle-host"
                          onClick={(e) => handleRespond(inv.id, 'accept', e)}
                          disabled={Boolean(actionBusyId)}
                        >
                          <SparkleEffect bursts={bursts} />
                          <Sparkles size={15} aria-hidden="true" />
                          <span>
                            {busyHere && actionBusyId.endsWith('accept')
                              ? 'Accepting...'
                              : 'Accept Invitation'}
                          </span>
                        </button>
                        <button
                          type="button"
                          className="proj-btn-danger"
                          onClick={() => handleRespond(inv.id, 'decline')}
                          disabled={Boolean(actionBusyId)}
                        >
                          <XCircle size={15} aria-hidden="true" />
                          <span>
                            {busyHere && actionBusyId.endsWith('decline')
                              ? 'Declining...'
                              : 'Decline'}
                          </span>
                        </button>
                      </>
                    )}
                  </div>
                )}
              </article>
            )
          })}
        </div>
      )}
    </motion.section>
  )
}

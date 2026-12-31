import { useCallback, useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Eye,
  EyeOff,
  KeyRound,
  LifeBuoy,
  Loader2,
  Lock,
  Mail,
  MailCheck,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react'
import { ApiError, authApi } from '../../services/api'
import '../../pages/AuthPages.css'
import './EmailServicesPanel.css'

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function formatSeconds(totalSeconds) {
  const safe = Math.max(0, totalSeconds)
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

function formatDateTime(isoString) {
  if (!isoString) return ''
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(isoString))
  } catch {
    return isoString
  }
}

export function EmailServicesPanel({
  accessToken,
  role,
  fallbackEmail,
  onPrimaryEmailUpdated,
  onNotificationsChanged,
}) {
  const shouldReduceMotion = useReducedMotion()

  const [settings, setSettings] = useState(null)
  const [loading, setLoading] = useState(true)
  const [bannerError, setBannerError] = useState('')
  const [bannerSuccess, setBannerSuccess] = useState('')

  // Modal state:
  // null | 'primary-init' | 'primary-otp' | 'backup-init' | 'backup-otp' | 'backup-remove'
  const [modalMode, setModalMode] = useState(null)
  const [targetEmailInput, setTargetEmailInput] = useState('')
  const [currentPassword, setCurrentPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [ackChecked, setAckChecked] = useState(false)

  // OTP Modal state
  const [activeRequestId, setActiveRequestId] = useState('')
  const [activeOtpTarget, setActiveOtpTarget] = useState('')
  const [otpInput, setOtpInput] = useState('')
  const [remainingAttempts, setRemainingAttempts] = useState(null)
  const [expirySeconds, setExpirySeconds] = useState(0)
  const [resendCooldown, setResendCooldown] = useState(0)

  const [modalError, setModalError] = useState('')
  const [modalNotice, setModalNotice] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [resending, setResending] = useState(false)

  const expiryDeadlineRef = useRef(0)
  const resendDeadlineRef = useRef(0)

  const syncTimers = useCallback((expiresIn, cooldown) => {
    const now = Date.now()
    const exp = Math.max(0, expiresIn ?? 300)
    const cool = Math.max(0, cooldown ?? 30)
    expiryDeadlineRef.current = now + exp * 1000
    resendDeadlineRef.current = now + cool * 1000
    setExpirySeconds(exp)
    setResendCooldown(cool)
  }, [])

  useEffect(() => {
    if (!accessToken) return undefined
    let cancelled = false
    authApi
      .getEmailSettings(accessToken)
      .then((res) => {
        if (cancelled) return
        setSettings(res)
        setBannerError('')
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setBannerError(err?.message || 'Unable to load Email Services right now.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accessToken])

  useEffect(() => {
    if (modalMode !== 'primary-otp' && modalMode !== 'backup-otp') return undefined
    const timer = window.setInterval(() => {
      const now = Date.now()
      setExpirySeconds(Math.max(0, Math.ceil((expiryDeadlineRef.current - now) / 1000)))
      setResendCooldown(Math.max(0, Math.ceil((resendDeadlineRef.current - now) / 1000)))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [modalMode])

  const closeModal = useCallback(() => {
    if (submitting) return
    setModalMode(null)
    setTargetEmailInput('')
    setCurrentPassword('')
    setShowPassword(false)
    setAckChecked(false)
    setOtpInput('')
    setModalError('')
    setModalNotice('')
    setRemainingAttempts(null)
  }, [submitting])

  useEffect(() => {
    if (!modalMode) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') closeModal()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [modalMode, closeModal])

  const primaryEmail = settings?.primary_email || fallbackEmail || ''
  const backupEmail = settings?.backup_email || ''
  const verificationStatus = settings?.verification_status || 'NOT_ADDED'
  const statusLabel = settings?.verification_status_label || 'Not Added'
  const pendingPrimary = settings?.pending_primary_change || null
  const pendingBackup = settings?.pending_backup_verification || null
  const schemaReady = settings?.schema_ready !== false

  const openPrimaryInitiate = () => {
    setBannerError('')
    setBannerSuccess('')
    setTargetEmailInput('')
    setCurrentPassword('')
    setShowPassword(false)
    setAckChecked(false)
    setModalError('')
    setModalNotice('')
    setModalMode('primary-init')
  }

  const openExistingPrimaryOtp = () => {
    if (!pendingPrimary) return
    setBannerError('')
    setBannerSuccess('')
    setActiveRequestId(pendingPrimary.request_id)
    setActiveOtpTarget(pendingPrimary.target_email)
    syncTimers(
      pendingPrimary.expires_in_seconds ?? 300,
      pendingPrimary.resend_cooldown_seconds ?? 0,
    )
    setRemainingAttempts(pendingPrimary.remaining_attempts ?? null)
    setOtpInput('')
    setModalError('')
    setModalNotice(`Enter the OTP sent to ${pendingPrimary.target_email}.`)
    setModalMode('primary-otp')
  }

  const openBackupInitiate = () => {
    setBannerError('')
    setBannerSuccess('')
    setTargetEmailInput(backupEmail || '')
    setCurrentPassword('')
    setShowPassword(false)
    setAckChecked(false)
    setModalError('')
    setModalNotice('')
    setModalMode('backup-init')
  }

  const openExistingBackupOtp = () => {
    if (!pendingBackup) return
    setBannerError('')
    setBannerSuccess('')
    setActiveRequestId(pendingBackup.request_id)
    setActiveOtpTarget(pendingBackup.target_email)
    syncTimers(
      pendingBackup.expires_in_seconds ?? 300,
      pendingBackup.resend_cooldown_seconds ?? 0,
    )
    setRemainingAttempts(pendingBackup.remaining_attempts ?? null)
    setOtpInput('')
    setModalError('')
    setModalNotice(`Enter the OTP sent to ${pendingBackup.target_email}.`)
    setModalMode('backup-otp')
  }

  const openBackupRemove = () => {
    setBannerError('')
    setBannerSuccess('')
    setCurrentPassword('')
    setShowPassword(false)
    setAckChecked(false)
    setModalError('')
    setModalNotice('')
    setModalMode('backup-remove')
  }

  const handlePrimaryInitiateSubmit = async (e) => {
    e.preventDefault()
    if (submitting) return
    setModalError('')

    const nextEmail = targetEmailInput.trim().toLowerCase()
    if (!nextEmail || !EMAIL_RE.test(nextEmail)) {
      setModalError('Please enter a valid new email address.')
      return
    }
    if (nextEmail === primaryEmail.toLowerCase()) {
      setModalError('New email must be different from your current registered email.')
      return
    }
    if (backupEmail && nextEmail === backupEmail.toLowerCase()) {
      setModalError(
        'New primary email cannot match your configured backup email. Remove or update your backup email first.',
      )
      return
    }
    if (!currentPassword) {
      setModalError('Please enter your current password to verify your identity.')
      return
    }
    if (!ackChecked) {
      setModalError('Please confirm that future logins and notifications will use the new email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.initiatePrimaryEmailChange(accessToken, {
        new_email: nextEmail,
        current_password: currentPassword,
      })
      if (res.settings) setSettings(res.settings)
      setActiveRequestId(res.request_id)
      setActiveOtpTarget(res.new_email || nextEmail)
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? 5)
      setOtpInput('')
      setCurrentPassword('')
      setModalNotice(res.message)
      setModalMode('primary-otp')
    } catch (err) {
      setModalError(err?.message || 'Could not start primary email change.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleBackupInitiateSubmit = async (e) => {
    e.preventDefault()
    if (submitting) return
    setModalError('')

    const nextBackup = targetEmailInput.trim().toLowerCase()
    if (!nextBackup || !EMAIL_RE.test(nextBackup)) {
      setModalError('Please enter a valid backup email address.')
      return
    }
    if (nextBackup === primaryEmail.toLowerCase()) {
      setModalError('Backup email must be different from your primary registered email.')
      return
    }
    if (!currentPassword) {
      setModalError('Please enter your current password before adding or updating a backup email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.initiateBackupEmail(accessToken, {
        backup_email: nextBackup,
        current_password: currentPassword,
      })
      if (res.settings) setSettings(res.settings)
      setActiveRequestId(res.request_id)
      setActiveOtpTarget(res.backup_email || nextBackup)
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? 5)
      setOtpInput('')
      setCurrentPassword('')
      setModalNotice(res.message)
      setModalMode('backup-otp')
    } catch (err) {
      setModalError(err?.message || 'Could not start backup email verification.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleVerifyOtpSubmit = async (e) => {
    e.preventDefault()
    if (submitting) return
    setModalError('')
    const code = otpInput.trim()
    if (!code) {
      setModalError('Please enter the verification code from your inbox.')
      return
    }

    setSubmitting(true)
    try {
      if (modalMode === 'primary-otp') {
        const res = await authApi.verifyPrimaryEmailChange(accessToken, {
          request_id: activeRequestId,
          otp: code,
        })
        if (res.settings) setSettings(res.settings)
        if (res.user) {
          onPrimaryEmailUpdated?.(res.user)
        } else if (res.primary_email) {
          onPrimaryEmailUpdated?.({ email: res.primary_email })
        }
        setBannerSuccess(res.message)
      } else {
        const res = await authApi.verifyBackupEmail(accessToken, {
          request_id: activeRequestId,
          otp: code,
        })
        if (res.settings) setSettings(res.settings)
        setBannerSuccess(res.message)
      }
      onNotificationsChanged?.()
      setModalMode(null)
      setOtpInput('')
    } catch (err) {
      if (err instanceof ApiError && typeof err.data?.remaining_attempts === 'number') {
        setRemainingAttempts(err.data.remaining_attempts)
      }
      setModalError(err?.message || 'Verification failed. Please check the code and try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResendModalOtp = async () => {
    if (!activeRequestId || resendCooldown > 0 || resending) return
    setModalError('')
    setResending(true)
    try {
      const fn =
        modalMode === 'primary-otp'
          ? authApi.resendPrimaryEmailOtp
          : authApi.resendBackupEmailOtp
      const res = await fn(accessToken, { request_id: activeRequestId })
      if (res.settings) setSettings(res.settings)
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? null)
      setOtpInput('')
      setModalNotice(res.message)
    } catch (err) {
      if (err instanceof ApiError && typeof err.data?.retry_after === 'number') {
        resendDeadlineRef.current = Date.now() + err.data.retry_after * 1000
        setResendCooldown(err.data.retry_after)
      }
      setModalError(err?.message || 'Unable to resend code right now.')
    } finally {
      setResending(false)
    }
  }

  const handleCancelPendingPrimary = async () => {
    setBannerError('')
    try {
      const res = await authApi.cancelPrimaryEmailChange(accessToken)
      if (res.settings) setSettings(res.settings)
      setBannerSuccess(res.message)
    } catch (err) {
      setBannerError(err?.message || 'Could not cancel pending request.')
    }
  }

  const handleRemoveBackupSubmit = async (e) => {
    e.preventDefault()
    if (submitting) return
    setModalError('')
    if (!currentPassword) {
      setModalError('Current password is required to remove your backup email.')
      return
    }
    if (!ackChecked) {
      setModalError('Please confirm that you want to remove your backup recovery email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.removeBackupEmail(accessToken, {
        current_password: currentPassword,
      })
      if (res.settings) setSettings(res.settings)
      setBannerSuccess(res.message)
      onNotificationsChanged?.()
      setModalMode(null)
      setCurrentPassword('')
    } catch (err) {
      setModalError(err?.message || 'Could not remove backup email.')
    } finally {
      setSubmitting(false)
    }
  }

  const statusBadgeClass =
    verificationStatus === 'VERIFIED'
      ? 'email-svc-status email-svc-status--verified'
      : verificationStatus === 'VERIFICATION_PENDING'
        ? 'email-svc-status email-svc-status--pending'
        : 'email-svc-status email-svc-status--not-added'

  return (
    <motion.section
      className="dash-panel email-svc-wrap"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.32 }}
      aria-labelledby="email-services-heading"
    >
      <div className="dash-panel__head" style={{ marginBottom: 4 }}>
        <div className="dash-panel__title-group">
          <span className="dash-panel__icon" aria-hidden="true">
            <MailCheck size={20} />
          </span>
          <div>
            <h2 id="email-services-heading" className="dash-panel__title">
              Email Services &amp; Account Recovery
            </h2>
            <p className="dash-panel__subtitle">
              Manage your primary {role === 'developer' ? 'Developer' : 'Client'} registered email and configure a private OTP-verified backup recovery email.
            </p>
          </div>
        </div>
        <span className="dash-role-pill">
          {role === 'developer' ? 'DEVELOPER' : 'CLIENT'} SECURITY
        </span>
      </div>

      {!schemaReady && (
        <div className="auth-alert auth-alert--info" role="status">
          <AlertTriangle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>
            {settings?.message ||
              'Run backend/phase7_email_settings_migration.sql in Supabase SQL Editor before saving Email Services changes.'}
          </span>
        </div>
      )}

      {bannerSuccess && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{bannerSuccess}</span>
        </div>
      )}

      {bannerError && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{bannerError}</span>
        </div>
      )}

      {loading ? (
        <div className="dash-loading-card" role="status">
          <Loader2 size={20} className="spin-icon" aria-hidden="true" />
          <span>Loading Email Services...</span>
        </div>
      ) : (
        <>
          <div className="email-svc-grid">
            {/* Primary Registered Email Card */}
            <article className="email-svc-card" aria-labelledby="primary-email-card-title">
              <div className="email-svc-card__head">
                <div className="email-svc-card__identity">
                  <span className="email-svc-card__icon" aria-hidden="true">
                    <Mail size={19} />
                  </span>
                  <div>
                    <h3 id="primary-email-card-title" className="email-svc-card__title">
                      Primary Registered Email
                    </h3>
                    <p className="email-svc-card__subtitle">
                      Used for sign-in, OTP verification, password resets, and project alerts.
                    </p>
                  </div>
                </div>
                <span className="email-svc-status email-svc-status--verified">
                  <ShieldCheck size={13} aria-hidden="true" />
                  <span>Active</span>
                </span>
              </div>

              <div className="email-svc-value-box">
                <span className="email-svc-value-box__email">{primaryEmail}</span>
              </div>

              {pendingPrimary && (
                <div className="email-svc-pending-banner" role="status">
                  <div>
                    <strong>Pending Email Change:</strong> awaiting OTP verification for{' '}
                    <strong>{pendingPrimary.target_email}</strong>.
                  </div>
                  <div className="email-svc-pending-actions">
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy"
                      style={{ padding: '7px 14px', fontSize: '0.82rem' }}
                      onClick={openExistingPrimaryOtp}
                    >
                      Enter Verification OTP
                    </button>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline"
                      style={{ padding: '7px 14px', fontSize: '0.82rem' }}
                      onClick={handleCancelPendingPrimary}
                    >
                      Cancel Change
                    </button>
                  </div>
                </div>
              )}

              <p className="email-svc-card__note">
                Changing your primary email preserves your existing ClarifyAI account UUID, role, projects, chat history, and verified backup email.
              </p>

              <div className="email-svc-card__actions">
                <button
                  type="button"
                  className="btn-bubble btn-bubble--navy"
                  onClick={openPrimaryInitiate}
                  disabled={!schemaReady}
                >
                  <Mail size={16} aria-hidden="true" />
                  <span>Change Email</span>
                </button>
              </div>
            </article>

            {/* Backup / Recovery Email Card */}
            <article className="email-svc-card" aria-labelledby="backup-email-card-title">
              <div className="email-svc-card__head">
                <div className="email-svc-card__identity">
                  <span className="email-svc-card__icon email-svc-card__icon--orange" aria-hidden="true">
                    <LifeBuoy size={19} />
                  </span>
                  <div>
                    <h3 id="backup-email-card-title" className="email-svc-card__title">
                      Backup / Recovery Email
                    </h3>
                    <p className="email-svc-card__subtitle">
                      Private secondary inbox used strictly if you ever lose access to your registered email.
                    </p>
                  </div>
                </div>
                <span className={statusBadgeClass}>
                  {verificationStatus === 'VERIFIED' ? (
                    <ShieldCheck size={13} aria-hidden="true" />
                  ) : verificationStatus === 'VERIFICATION_PENDING' ? (
                    <Clock3 size={13} aria-hidden="true" />
                  ) : (
                    <ShieldAlert size={13} aria-hidden="true" />
                  )}
                  <span>{statusLabel}</span>
                </span>
              </div>

              <div className="email-svc-value-box">
                {backupEmail ? (
                  <span className="email-svc-value-box__email">{backupEmail}</span>
                ) : (
                  <span className="email-svc-value-box__empty">
                    No backup email configured yet
                  </span>
                )}
              </div>

              {pendingBackup && verificationStatus === 'VERIFICATION_PENDING' && (
                <div className="email-svc-pending-banner" role="status">
                  <div>
                    <strong>Verification Pending:</strong> verify ownership of{' '}
                    <strong>{pendingBackup.target_email}</strong> before it can recover your account.
                  </div>
                  <div className="email-svc-pending-actions">
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy"
                      style={{ padding: '7px 14px', fontSize: '0.82rem' }}
                      onClick={openExistingBackupOtp}
                    >
                      Verify Backup OTP
                    </button>
                  </div>
                </div>
              )}

              <p className="email-svc-card__note">
                {settings?.backup_email_verified && settings?.backup_email_verified_at
                  ? `Verified on ${formatDateTime(settings.backup_email_verified_at)}. Never shared publicly and never replaces your primary email automatically.`
                  : 'Backup email must differ from your primary email. Unverified backup emails cannot be used for recovery.'}
              </p>

              <div className="email-svc-card__actions">
                <button
                  type="button"
                  className="btn-bubble btn-bubble--navy"
                  onClick={openBackupInitiate}
                  disabled={!schemaReady}
                >
                  <ShieldCheck size={16} aria-hidden="true" />
                  <span>{backupEmail ? 'Update Backup Email' : 'Add Backup Email'}</span>
                </button>
                {backupEmail && (
                  <button
                    type="button"
                    className="proj-btn-danger"
                    onClick={openBackupRemove}
                    disabled={!schemaReady}
                  >
                    <Trash2 size={15} aria-hidden="true" />
                    <span>Remove</span>
                  </button>
                )}
              </div>
            </article>
          </div>

          {/* Account Recovery Guide */}
          <div className="email-svc-recovery-guide">
            <div className="email-svc-recovery-guide__body">
              <h3 className="email-svc-recovery-guide__title">
                <KeyRound size={17} aria-hidden="true" />
                <span>How Backup Account Recovery Works</span>
              </h3>
              <ol className="email-svc-recovery-guide__steps">
                <li>
                  If you lose access to your primary registered email, select{' '}
                  <strong>Forgot Registered Email? / Recover Account</strong> on the Login page.
                </li>
                <li>
                  Verify the time-limited OTP sent to your <strong>Verified</strong> backup email.
                </li>
                <li>
                  Enter and OTP-verify a brand-new primary email to regain access while keeping all projects intact.
                </li>
              </ol>
            </div>
          </div>
        </>
      )}

      {/* Interactive Modal for Initiate / Confirm / Verify OTP / Remove */}
      {modalMode && (
        <div
          className="email-svc-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="email-svc-modal-heading"
          onClick={(e) => {
            if (e.target === e.currentTarget) closeModal()
          }}
        >
          <div className="email-svc-modal-card">
            <div className="email-svc-modal-head">
              <div>
                <h3 id="email-svc-modal-heading" className="email-svc-modal-title">
                  {modalMode === 'primary-init' && 'Change Primary Registered Email'}
                  {modalMode === 'primary-otp' && 'Verify New Primary Email'}
                  {modalMode === 'backup-init' &&
                    (backupEmail ? 'Update Backup Recovery Email' : 'Add Backup Recovery Email')}
                  {modalMode === 'backup-otp' && 'Verify Backup Recovery Email'}
                  {modalMode === 'backup-remove' && 'Remove Backup Recovery Email'}
                </h3>
                <p className="email-svc-modal-subtitle">
                  {modalMode === 'primary-init' &&
                    'Verify your current password, then confirm your new email with a one-time OTP.'}
                  {modalMode === 'primary-otp' &&
                    `Enter the verification code sent to ${activeOtpTarget}.`}
                  {modalMode === 'backup-init' &&
                    'Verify your password and prove ownership of your backup inbox via OTP.'}
                  {modalMode === 'backup-otp' &&
                    `Enter the verification code sent to ${activeOtpTarget}.`}
                  {modalMode === 'backup-remove' &&
                    'Confirm removal with your current password. Account recovery via this backup email will stop immediately.'}
                </p>
              </div>
              <button
                type="button"
                className="email-svc-modal-close"
                onClick={closeModal}
                aria-label="Close modal"
                disabled={submitting}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </div>

            {modalNotice && (
              <div className="auth-alert auth-alert--info" role="status">
                <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{modalNotice}</span>
              </div>
            )}

            {modalError && (
              <div className="auth-alert auth-alert--error" role="alert">
                <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{modalError}</span>
              </div>
            )}

            {(modalMode === 'primary-init' || modalMode === 'backup-init') && (
              <form
                className="auth-form"
                onSubmit={
                  modalMode === 'primary-init'
                    ? handlePrimaryInitiateSubmit
                    : handleBackupInitiateSubmit
                }
                noValidate
              >
                <div className="email-svc-confirm-box">
                  <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                  <span>
                    {modalMode === 'primary-init'
                      ? `Current primary email (${primaryEmail}) stays active until OTP verification on your new email succeeds.`
                      : 'Adding or changing a backup email does not change your primary login email.'}
                  </span>
                </div>

                <div className="auth-field">
                  <label htmlFor="email-svc-target-input" className="auth-label">
                    {modalMode === 'primary-init'
                      ? 'New Primary Email Address'
                      : 'Backup Recovery Email Address'}
                  </label>
                  <div className="auth-input-wrap">
                    <span className="auth-input-icon" aria-hidden="true">
                      <Mail size={18} />
                    </span>
                    <input
                      id="email-svc-target-input"
                      type="email"
                      className="auth-input"
                      placeholder={
                        modalMode === 'primary-init'
                          ? 'new.primary@company.com'
                          : 'recovery.inbox@example.com'
                      }
                      value={targetEmailInput}
                      onChange={(e) => setTargetEmailInput(e.target.value)}
                      required
                      autoFocus
                    />
                  </div>
                </div>

                <div className="auth-field">
                  <label htmlFor="email-svc-password-input" className="auth-label">
                    Current Account Password
                  </label>
                  <div className="auth-input-wrap">
                    <span className="auth-input-icon" aria-hidden="true">
                      <Lock size={18} />
                    </span>
                    <input
                      id="email-svc-password-input"
                      type={showPassword ? 'text' : 'password'}
                      className="auth-input auth-input--with-toggle"
                      placeholder="Confirm your current password"
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                      required
                    />
                    <button
                      type="button"
                      className="auth-input-toggle"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                </div>

                {modalMode === 'primary-init' && (
                  <label className="email-svc-checkbox-row">
                    <input
                      type="checkbox"
                      checked={ackChecked}
                      onChange={(e) => setAckChecked(e.target.checked)}
                    />
                    <span>
                      I understand that my old email will no longer sign me in once verified, and all future OTPs and project notifications will move to the new email.
                    </span>
                  </label>
                )}

                <div className="email-svc-modal-actions">
                  <button
                    type="button"
                    className="btn-bubble btn-bubble--outline"
                    onClick={closeModal}
                    disabled={submitting}
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="btn-bubble btn-bubble--navy"
                    disabled={submitting}
                  >
                    {submitting ? (
                      <>
                        <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                        <span>Sending OTP...</span>
                      </>
                    ) : (
                      <span>Send Verification OTP</span>
                    )}
                  </button>
                </div>
              </form>
            )}

            {(modalMode === 'primary-otp' || modalMode === 'backup-otp') && (
              <form className="auth-form" onSubmit={handleVerifyOtpSubmit} noValidate>
                <div className="auth-otp-meta">
                  <span className="auth-otp-target">{activeOtpTarget}</span>
                  <span className="auth-otp-timer" aria-live="polite">
                    <Clock3 size={13} aria-hidden="true" />
                    {expirySeconds > 0
                      ? `Expires in ${formatSeconds(expirySeconds)}`
                      : 'Code expired'}
                  </span>
                </div>

                <div className="auth-field">
                  <div className="auth-label-row">
                    <label htmlFor="email-svc-otp-input" className="auth-label">
                      Verification Code
                    </label>
                    {remainingAttempts !== null && (
                      <span className="auth-field-hint">
                        {remainingAttempts} attempt{remainingAttempts === 1 ? '' : 's'} left
                      </span>
                    )}
                  </div>
                  <div className="auth-input-wrap">
                    <span className="auth-input-icon" aria-hidden="true">
                      <KeyRound size={18} />
                    </span>
                    <input
                      id="email-svc-otp-input"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      className="auth-input auth-input--otp"
                      placeholder="Enter 6-digit OTP"
                      value={otpInput}
                      onChange={(e) => setOtpInput(e.target.value)}
                      autoFocus
                      required
                    />
                  </div>
                </div>

                <div className="auth-secondary-actions">
                  <button
                    type="button"
                    className="auth-text-btn"
                    onClick={handleResendModalOtp}
                    disabled={resending || resendCooldown > 0}
                  >
                    <RefreshCw
                      size={14}
                      className={resending ? 'spin-icon' : ''}
                      aria-hidden="true"
                    />
                    <span>
                      {resending
                        ? 'Sending...'
                        : resendCooldown > 0
                          ? `Resend in ${resendCooldown}s`
                          : 'Resend Code'}
                    </span>
                  </button>

                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline"
                      onClick={closeModal}
                      disabled={submitting}
                    >
                      Close
                    </button>
                    <button
                      type="submit"
                      className="btn-bubble btn-bubble--navy"
                      disabled={submitting || expirySeconds === 0}
                    >
                      {submitting ? (
                        <>
                          <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                          <span>Verifying...</span>
                        </>
                      ) : (
                        <span>
                          {modalMode === 'primary-otp' ? 'Verify & Update Email' : 'Verify Backup Email'}
                        </span>
                      )}
                    </button>
                  </div>
                </div>
              </form>
            )}

            {modalMode === 'backup-remove' && (
              <form className="auth-form" onSubmit={handleRemoveBackupSubmit} noValidate>
                <div className="email-svc-confirm-box">
                  <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                  <span>
                    Removing <strong>{backupEmail}</strong> disables backup-email account recovery until you add and verify a new address.
                  </span>
                </div>

                <div className="auth-field">
                  <label htmlFor="email-svc-remove-pwd" className="auth-label">
                    Current Account Password
                  </label>
                  <div className="auth-input-wrap">
                    <span className="auth-input-icon" aria-hidden="true">
                      <Lock size={18} />
                    </span>
                    <input
                      id="email-svc-remove-pwd"
                      type={showPassword ? 'text' : 'password'}
                      className="auth-input auth-input--with-toggle"
                      placeholder="Confirm your current password"
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                      required
                      autoFocus
                    />
                    <button
                      type="button"
                      className="auth-input-toggle"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                </div>

                <label className="email-svc-checkbox-row">
                  <input
                    type="checkbox"
                    checked={ackChecked}
                    onChange={(e) => setAckChecked(e.target.checked)}
                  />
                  <span>I confirm removing this backup recovery email from my account.</span>
                </label>

                <div className="email-svc-modal-actions">
                  <button
                    type="button"
                    className="btn-bubble btn-bubble--outline"
                    onClick={closeModal}
                    disabled={submitting}
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="proj-btn-danger"
                    disabled={submitting}
                  >
                    {submitting ? 'Removing...' : 'Remove Backup Email'}
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      )}
    </motion.section>
  )
}

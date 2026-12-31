import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock3,
  KeyRound,
  LifeBuoy,
  Loader2,
  Mail,
  RefreshCw,
} from 'lucide-react'
import { AuthLayout } from '../components/AuthLayout'
import { SparkleEffect } from '../components/SparkleEffect'
import { useAuth } from '../context/AuthContext'
import { ApiError, authApi } from '../services/api'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import './AuthPages.css'

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function formatSeconds(totalSeconds) {
  const safe = Math.max(0, totalSeconds)
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export function RecoverAccountPage() {
  const shouldReduceMotion = useReducedMotion()
  const navigate = useNavigate()
  const { isAuthenticated, dashboardPath } = useAuth()
  const submitBursts = useSparkleBursts()

  // Steps: 'backup-email' | 'backup-otp' | 'new-email' | 'new-email-otp'
  const [step, setStep] = useState('backup-email')
  const [backupEmail, setBackupEmail] = useState('')
  const [recoveryToken, setRecoveryToken] = useState('')
  const [recoveryGrantToken, setRecoveryGrantToken] = useState('')
  const [newEmail, setNewEmail] = useState('')
  const [newEmailToken, setNewEmailToken] = useState('')

  const [otpCode, setOtpCode] = useState('')
  const [expirySeconds, setExpirySeconds] = useState(0)
  const [resendCooldown, setResendCooldown] = useState(0)
  const [remainingAttempts, setRemainingAttempts] = useState(null)

  const [notice, setNotice] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [resending, setResending] = useState(false)

  const expiryDeadlineRef = useRef(0)
  const resendDeadlineRef = useRef(0)

  useEffect(() => {
    if (step !== 'backup-otp' && step !== 'new-email-otp') return undefined
    const timer = window.setInterval(() => {
      const now = Date.now()
      setExpirySeconds(Math.max(0, Math.ceil((expiryDeadlineRef.current - now) / 1000)))
      setResendCooldown(Math.max(0, Math.ceil((resendDeadlineRef.current - now) / 1000)))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [step])

  const syncTimers = (expiresIn, cooldown) => {
    const now = Date.now()
    const expSec = Math.max(0, expiresIn ?? 300)
    const coolSec = Math.max(0, cooldown ?? 30)
    expiryDeadlineRef.current = now + expSec * 1000
    resendDeadlineRef.current = now + coolSec * 1000
    setExpirySeconds(expSec)
    setResendCooldown(coolSec)
  }

  if (isAuthenticated && dashboardPath) {
    return <Navigate to={dashboardPath} replace />
  }

  const handleBackupInitiate = async (e) => {
    e.preventDefault()
    if (submitting) return
    submitBursts.triggerBurst(e)
    setErrorMsg('')
    setNotice('')

    const cleaned = backupEmail.trim().toLowerCase()
    if (!cleaned || !EMAIL_RE.test(cleaned)) {
      setErrorMsg('Please enter a valid backup email address.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.initiateAccountRecovery({ backup_email: cleaned })
      setRecoveryToken(res.recovery_token)
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? 5)
      setOtpCode('')
      setNotice(res.message)
      setStep('backup-otp')
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to process account recovery right now.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleBackupOtpVerify = async (e) => {
    e.preventDefault()
    if (submitting) return
    submitBursts.triggerBurst(e)
    setErrorMsg('')
    setNotice('')

    const cleanedOtp = otpCode.trim()
    if (!cleanedOtp) {
      setErrorMsg('Please enter the verification code from your backup email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.verifyRecoveryBackupOtp({
        recovery_token: recoveryToken,
        otp: cleanedOtp,
      })
      setRecoveryGrantToken(res.recovery_grant_token)
      setOtpCode('')
      setRemainingAttempts(null)
      setNotice(res.message)
      setStep('new-email')
    } catch (err) {
      if (err instanceof ApiError && typeof err.data?.remaining_attempts === 'number') {
        setRemainingAttempts(err.data.remaining_attempts)
      }
      setErrorMsg(err?.message || 'Invalid or expired recovery verification code.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleNewEmailInitiate = async (e) => {
    e.preventDefault()
    if (submitting) return
    submitBursts.triggerBurst(e)
    setErrorMsg('')
    setNotice('')

    const cleaned = newEmail.trim().toLowerCase()
    if (!cleaned || !EMAIL_RE.test(cleaned)) {
      setErrorMsg('Please enter a valid new primary email address.')
      return
    }
    if (cleaned === backupEmail.trim().toLowerCase()) {
      setErrorMsg('New primary email must be different from your backup recovery email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.initiateRecoveryNewPrimary({
        recovery_grant_token: recoveryGrantToken,
        new_email: cleaned,
      })
      setNewEmailToken(res.new_email_token)
      setNewEmail(res.new_email || cleaned)
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? 5)
      setOtpCode('')
      setNotice(res.message)
      setStep('new-email-otp')
    } catch (err) {
      setErrorMsg(err?.message || 'Could not initiate verification for the new primary email.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleNewEmailVerify = async (e) => {
    e.preventDefault()
    if (submitting) return
    submitBursts.triggerBurst(e)
    setErrorMsg('')
    setNotice('')

    const cleanedOtp = otpCode.trim()
    if (!cleanedOtp) {
      setErrorMsg('Please enter the verification code sent to your new primary email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.verifyRecoveryNewPrimary({
        recovery_grant_token: recoveryGrantToken,
        new_email_token: newEmailToken,
        otp: cleanedOtp,
      })
      navigate('/login', {
        replace: true,
        state: {
          prefillEmail: res.recovered_email || newEmail.trim().toLowerCase(),
          prefillRole: res.role || '',
          notice: res.message,
          noticeType: 'success',
        },
      })
    } catch (err) {
      if (err instanceof ApiError && typeof err.data?.remaining_attempts === 'number') {
        setRemainingAttempts(err.data.remaining_attempts)
      }
      setErrorMsg(err?.message || 'Could not verify the new email code.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResend = async () => {
    if (resendCooldown > 0 || resending) return
    setErrorMsg('')
    setResending(true)
    try {
      const res =
        step === 'backup-otp'
          ? await authApi.resendRecoveryBackupOtp({ recovery_token: recoveryToken })
          : await authApi.resendRecoveryNewPrimaryOtp({
              recovery_grant_token: recoveryGrantToken,
              new_email_token: newEmailToken,
            })
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? 5)
      setOtpCode('')
      setNotice(res.message)
    } catch (err) {
      if (err instanceof ApiError && typeof err.data?.retry_after === 'number') {
        resendDeadlineRef.current = Date.now() + err.data.retry_after * 1000
        setResendCooldown(err.data.retry_after)
      }
      setErrorMsg(err?.message || 'Could not resend verification code right now.')
    } finally {
      setResending(false)
    }
  }

  const resetRecoveryFlow = () => {
    setStep('backup-email')
    setRecoveryToken('')
    setRecoveryGrantToken('')
    setNewEmail('')
    setNewEmailToken('')
    setOtpCode('')
    setErrorMsg('')
    setNotice('')
    setRemainingAttempts(null)
  }

  const titles = {
    'backup-email': {
      eyebrow: 'Verified Backup Recovery',
      title: 'Recover Your Account Email',
      subtitle:
        'Enter your verified backup email address. We never disclose whether an account is registered.',
    },
    'backup-otp': {
      eyebrow: 'Step 2 of 4 — Backup OTP',
      title: 'Verify Your Backup Inbox',
      subtitle: 'Enter the recovery code sent if your backup email is verified on ClarifyAI.',
    },
    'new-email': {
      eyebrow: 'Step 3 of 4 — New Primary Email',
      title: 'Set a New Primary Email',
      subtitle: 'Choose a new email address to use for all future logins and project notifications.',
    },
    'new-email-otp': {
      eyebrow: 'Step 4 of 4 — Confirm New Email',
      title: 'Verify New Primary Email',
      subtitle: 'Confirm ownership of your new primary email address to finalize account recovery.',
    },
  }

  const meta = titles[step]

  return (
    <AuthLayout
      eyebrow={meta.eyebrow}
      title={meta.title}
      subtitle={meta.subtitle}
      footerNote={
        <>
          Remembered your registered email?
          <Link to="/login" className="auth-footer-link">
            Back to Login
          </Link>
        </>
      }
    >
      <AnimatePresence mode="wait">
        {step === 'backup-email' && (
          <motion.form
            key="rec-backup-email"
            className="auth-form"
            onSubmit={handleBackupInitiate}
            noValidate
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: -10 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: 10 }}
          >
            {errorMsg && (
              <div className="auth-alert auth-alert--error" role="alert">
                <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{errorMsg}</span>
              </div>
            )}

            <div className="auth-field">
              <label htmlFor="recover-backup-email" className="auth-label">
                Verified Backup Email
              </label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon" aria-hidden="true">
                  <LifeBuoy size={18} />
                </span>
                <input
                  id="recover-backup-email"
                  type="email"
                  className="auth-input"
                  placeholder="backup@company.com"
                  autoComplete="email"
                  value={backupEmail}
                  onChange={(e) => setBackupEmail(e.target.value)}
                  required
                  autoFocus
                />
              </div>
              <span className="auth-field-hint">
                Only a previously verified backup email can complete account recovery.
              </span>
            </div>

            <motion.button
              type="submit"
              className="btn-bubble btn-bubble--navy auth-submit-btn"
              disabled={submitting}
              whileHover={shouldReduceMotion || submitting ? undefined : { scale: 1.02, y: -1 }}
              whileTap={shouldReduceMotion || submitting ? undefined : { scale: 0.96, y: 1 }}
            >
              {submitting ? (
                <>
                  <Loader2 size={18} className="spin-icon" aria-hidden="true" />
                  <span>Sending Recovery Code...</span>
                </>
              ) : (
                <>
                  <span>Send Recovery OTP</span>
                  <ArrowRight size={17} aria-hidden="true" />
                </>
              )}
              <SparkleEffect bursts={submitBursts.bursts} />
            </motion.button>
          </motion.form>
        )}

        {(step === 'backup-otp' || step === 'new-email-otp') && (
          <motion.form
            key={step}
            className="auth-form"
            onSubmit={step === 'backup-otp' ? handleBackupOtpVerify : handleNewEmailVerify}
            noValidate
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: 10 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: -10 }}
          >
            <div className="auth-otp-meta">
              <span className="auth-otp-target">
                {step === 'backup-otp' ? backupEmail.trim().toLowerCase() : newEmail}
              </span>
              <span className="auth-otp-timer" aria-live="polite">
                <Clock3 size={13} aria-hidden="true" />
                {expirySeconds > 0 ? `Expires in ${formatSeconds(expirySeconds)}` : 'Code expired'}
              </span>
            </div>

            {notice && (
              <div className="auth-alert auth-alert--info" role="status">
                <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{notice}</span>
              </div>
            )}

            {errorMsg && (
              <div className="auth-alert auth-alert--error" role="alert">
                <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{errorMsg}</span>
              </div>
            )}

            <div className="auth-field">
              <div className="auth-label-row">
                <label htmlFor="recover-otp-input" className="auth-label">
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
                  id="recover-otp-input"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  className="auth-input auth-input--otp"
                  placeholder="Enter 6-digit OTP"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                  required
                  autoFocus
                />
              </div>
            </div>

            <motion.button
              type="submit"
              className="btn-bubble btn-bubble--navy auth-submit-btn"
              disabled={submitting || expirySeconds === 0}
              whileHover={
                shouldReduceMotion || submitting || expirySeconds === 0
                  ? undefined
                  : { scale: 1.02, y: -1 }
              }
              whileTap={
                shouldReduceMotion || submitting || expirySeconds === 0
                  ? undefined
                  : { scale: 0.96, y: 1 }
              }
            >
              {submitting ? (
                <>
                  <Loader2 size={18} className="spin-icon" aria-hidden="true" />
                  <span>Verifying...</span>
                </>
              ) : (
                <>
                  <span>
                    {step === 'backup-otp' ? 'Verify Backup OTP' : 'Complete Account Recovery'}
                  </span>
                  <ArrowRight size={17} aria-hidden="true" />
                </>
              )}
              <SparkleEffect bursts={submitBursts.bursts} />
            </motion.button>

            <div className="auth-secondary-actions">
              <button
                type="button"
                className="auth-text-btn"
                onClick={resetRecoveryFlow}
              >
                <ArrowLeft size={14} aria-hidden="true" />
                <span>Start over</span>
              </button>

              <button
                type="button"
                className="auth-text-btn"
                onClick={handleResend}
                disabled={resending || resendCooldown > 0}
              >
                <RefreshCw size={14} className={resending ? 'spin-icon' : ''} aria-hidden="true" />
                <span>
                  {resending
                    ? 'Sending...'
                    : resendCooldown > 0
                      ? `Resend in ${resendCooldown}s`
                      : 'Resend Code'}
                </span>
              </button>
            </div>
          </motion.form>
        )}

        {step === 'new-email' && (
          <motion.form
            key="rec-new-email"
            className="auth-form"
            onSubmit={handleNewEmailInitiate}
            noValidate
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: 10 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: -10 }}
          >
            {notice && (
              <div className="auth-alert auth-alert--success" role="status">
                <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{notice}</span>
              </div>
            )}

            {errorMsg && (
              <div className="auth-alert auth-alert--error" role="alert">
                <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
                <span>{errorMsg}</span>
              </div>
            )}

            <div className="auth-field">
              <label htmlFor="recover-new-email" className="auth-label">
                New Primary Email Address
              </label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon" aria-hidden="true">
                  <Mail size={18} />
                </span>
                <input
                  id="recover-new-email"
                  type="email"
                  className="auth-input"
                  placeholder="new.primary@company.com"
                  autoComplete="email"
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  required
                  autoFocus
                />
              </div>
              <span className="auth-field-hint">
                Must differ from your backup email and not belong to another ClarifyAI account.
              </span>
            </div>

            <motion.button
              type="submit"
              className="btn-bubble btn-bubble--navy auth-submit-btn"
              disabled={submitting}
              whileHover={shouldReduceMotion || submitting ? undefined : { scale: 1.02, y: -1 }}
              whileTap={shouldReduceMotion || submitting ? undefined : { scale: 0.96, y: 1 }}
            >
              {submitting ? (
                <>
                  <Loader2 size={18} className="spin-icon" aria-hidden="true" />
                  <span>Sending Verification OTP...</span>
                </>
              ) : (
                <>
                  <span>Verify New Email Address</span>
                  <ArrowRight size={17} aria-hidden="true" />
                </>
              )}
              <SparkleEffect bursts={submitBursts.bursts} />
            </motion.button>
          </motion.form>
        )}
      </AnimatePresence>
    </AuthLayout>
  )
}

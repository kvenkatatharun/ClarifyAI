import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  BriefcaseBusiness,
  CheckCircle2,
  Clock3,
  Code2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  RefreshCw,
} from 'lucide-react'
import { AuthLayout } from '../components/AuthLayout'
import { SparkleEffect } from '../components/SparkleEffect'
import { getDashboardPathForRole, useAuth } from '../context/AuthContext'
import { ApiError, authApi } from '../services/api'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import './AuthPages.css'

const ROLE_OPTIONS = [
  {
    value: 'client',
    label: 'CLIENT',
    description: 'Project owner & requester workspace',
    Icon: BriefcaseBusiness,
  },
  {
    value: 'developer',
    label: 'DEVELOPER',
    description: 'Builder & requirement analyst workspace',
    Icon: Code2,
  },
]

function formatSeconds(totalSeconds) {
  const safe = Math.max(0, totalSeconds)
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
}

export function LoginPage() {
  const shouldReduceMotion = useReducedMotion()
  const location = useLocation()
  const navigate = useNavigate()
  const { isAuthenticated, dashboardPath, setVerifiedSession } = useAuth()

  const loginBursts = useSparkleBursts()
  const verifyBursts = useSparkleBursts()

  const [selectedRole, setSelectedRole] = useState(() => location.state?.prefillRole || '')
  const [email, setEmail] = useState(() => location.state?.prefillEmail || '')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)

  const [step, setStep] = useState('password') // 'password' | 'otp'
  const [pendingToken, setPendingToken] = useState('')
  const [otpTargetEmail, setOtpTargetEmail] = useState('')
  const [otpCode, setOtpCode] = useState('')
  const [expirySeconds, setExpirySeconds] = useState(0)
  const [resendCooldown, setResendCooldown] = useState(0)
  const [remainingAttempts, setRemainingAttempts] = useState(null)

  const [notice, setNotice] = useState(() => location.state?.notice || '')
  const [noticeType, setNoticeType] = useState(() => location.state?.noticeType || 'info')
  const [errorMsg, setErrorMsg] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [resending, setResending] = useState(false)

  const expiryDeadlineRef = useRef(0)
  const resendDeadlineRef = useRef(0)

  useEffect(() => {
    if (step !== 'otp') return undefined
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

  const handlePasswordSubmit = async (event) => {
    event.preventDefault()
    if (submitting) return
    loginBursts.triggerBurst(event)
    setErrorMsg('')
    setNotice('')

    if (selectedRole !== 'client' && selectedRole !== 'developer') {
      setErrorMsg('Please select Client or Developer before signing in.')
      return
    }

    const normalizedEmail = email.trim().toLowerCase()
    if (!normalizedEmail || !password) {
      setErrorMsg('Invalid email or password')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.login({
        role: selectedRole,
        email: normalizedEmail,
        password,
      })

      setPendingToken(res.pending_login_token)
      setOtpTargetEmail(res.email || normalizedEmail)
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? null)
      setOtpCode('')
      setStep('otp')
      setNotice(
        `A ${selectedRole.toUpperCase()} verification code was sent to your email. Enter it below to unlock your dashboard.`,
      )
      setNoticeType('info')
    } catch (err) {
      if (err instanceof ApiError && err.data?.retryable && err.data?.pending_login_token) {
        setPendingToken(err.data.pending_login_token)
        setOtpTargetEmail(err.data.email || normalizedEmail)
        syncTimers(err.data.expires_in_seconds ?? 300, err.data.resend_cooldown_seconds ?? 0)
        setOtpCode('')
        setStep('otp')
        setErrorMsg(err.message)
      } else {
        setErrorMsg(err?.message || 'Unable to sign in right now. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleOtpSubmit = async (event) => {
    event.preventDefault()
    if (submitting) return
    verifyBursts.triggerBurst(event)
    setErrorMsg('')
    setNotice('')

    const cleanedOtp = otpCode.trim()
    if (!cleanedOtp) {
      setErrorMsg('Please enter the verification code from your email.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.verifyOtp({
        pending_login_token: pendingToken,
        otp: cleanedOtp,
      })
      setVerifiedSession(res.session, res.user, res.verified_at || null)
      const targetPath =
        res.redirect_to || getDashboardPathForRole(res.user?.role) || '/login'
      navigate(targetPath, { replace: true })
    } catch (err) {
      if (err instanceof ApiError) {
        if (typeof err.data?.remaining_attempts === 'number') {
          setRemainingAttempts(err.data.remaining_attempts)
        }
        setErrorMsg(err.message)
        if (
          err.data?.locked ||
          err.data?.code === 'PENDING_INVALID' ||
          err.data?.code === 'OTP_EXPIRED' ||
          err.data?.code === 'ROLE_MISMATCH' ||
          err.data?.code === 'ROLE_MISSING'
        ) {
          resendDeadlineRef.current = 0
          setResendCooldown(0)
        }
      } else {
        setErrorMsg('Verification failed. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleResendOtp = async () => {
    if (!pendingToken || resendCooldown > 0 || resending) return
    setErrorMsg('')
    setNotice('')
    setResending(true)

    try {
      const res = await authApi.resendOtp({ pending_login_token: pendingToken })
      syncTimers(res.expires_in_seconds ?? 300, res.resend_cooldown_seconds ?? 30)
      setRemainingAttempts(res.max_attempts ?? null)
      setOtpCode('')
      setNotice('A fresh verification code has been sent to your email.')
      setNoticeType('success')
    } catch (err) {
      if (err instanceof ApiError && typeof err.data?.retry_after === 'number') {
        resendDeadlineRef.current = Date.now() + err.data.retry_after * 1000
        setResendCooldown(err.data.retry_after)
      }
      setErrorMsg(err?.message || 'Could not resend verification code. Please try again.')
    } finally {
      setResending(false)
    }
  }

  const handleResetToPasswordStep = () => {
    setStep('password')
    setPendingToken('')
    setOtpCode('')
    setErrorMsg('')
    setNotice('')
    setRemainingAttempts(null)
  }

  return (
    <AuthLayout
      eyebrow={step === 'password' ? 'Role-Verified Secure Login' : 'Email OTP Verification'}
      title={step === 'password' ? 'Welcome Back to ClarifyAI' : 'Verify Your Sign-In'}
      subtitle={
        step === 'password'
          ? 'Choose your account type, enter your credentials, and verify with a one-time email code.'
          : 'Enter the verification code sent to your account email to open your Dashboard.'
      }
      footerNote={
        <>
          New to ClarifyAI?
          <Link to="/register" className="auth-footer-link">
            Create Account
          </Link>
        </>
      }
    >
      <AnimatePresence mode="wait">
        {step === 'password' ? (
          <motion.form
            key="login-step-password"
            className="auth-form"
            onSubmit={handlePasswordSubmit}
            noValidate
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: -12 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: 12 }}
            transition={{ duration: 0.25 }}
          >
            {notice && (
              <div
                className={`auth-alert ${
                  noticeType === 'success' ? 'auth-alert--success' : 'auth-alert--info'
                }`}
                role="status"
              >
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
              <span id="login-role-label" className="auth-label">
                Select Account Type
              </span>
              <div
                className="auth-role-grid"
                role="radiogroup"
                aria-labelledby="login-role-label"
              >
                {ROLE_OPTIONS.map((opt) => {
                  const IconComponent = opt.Icon
                  const active = selectedRole === opt.value
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      className={`auth-role-card ${active ? 'auth-role-card--active' : ''}`}
                      onClick={() => {
                        setSelectedRole(opt.value)
                        setErrorMsg('')
                      }}
                    >
                      <span className="auth-role-card__top">
                        <span className="auth-role-card__icon" aria-hidden="true">
                          <IconComponent size={16} />
                        </span>
                        <span className="auth-role-card__badge">{opt.label}</span>
                      </span>
                      <span className="auth-role-card__desc">{opt.description}</span>
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="auth-field">
              <label htmlFor="login-email" className="auth-label">
                Email Address
              </label>
              <div className="auth-input-wrap">
                <span className="auth-input-icon" aria-hidden="true">
                  <Mail size={18} />
                </span>
                <input
                  id="login-email"
                  type="email"
                  className="auth-input"
                  placeholder="you@company.com"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="auth-field">
              <div className="auth-label-row">
                <label htmlFor="login-password" className="auth-label">
                  Password
                </label>
                <Link to="/forgot-password" className="auth-inline-link">
                  Forgot Password?
                </Link>
              </div>
              <div className="auth-input-wrap">
                <span className="auth-input-icon" aria-hidden="true">
                  <Lock size={18} />
                </span>
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  className="auth-input auth-input--with-toggle"
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  className="auth-input-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? (
                    <EyeOff size={16} aria-hidden="true" />
                  ) : (
                    <Eye size={16} aria-hidden="true" />
                  )}
                </button>
              </div>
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
                  <span>Sending OTP Email...</span>
                </>
              ) : (
                <>
                  <span>Login</span>
                  <ArrowRight size={17} aria-hidden="true" />
                </>
              )}
              <SparkleEffect bursts={loginBursts.bursts} />
            </motion.button>

            <div className="auth-secondary-actions" style={{ justifyContent: 'center' }}>
              <Link to="/recover-account" className="auth-inline-link">
                Forgot Registered Email? Recover Account
              </Link>
            </div>
          </motion.form>
        ) : (
          <motion.form
            key="login-step-otp"
            className="auth-form"
            onSubmit={handleOtpSubmit}
            noValidate
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: 12 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
            exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, x: -12 }}
            transition={{ duration: 0.25 }}
          >
            <div className="auth-otp-meta">
              <span className="auth-otp-target">
                {otpTargetEmail} ({selectedRole.toUpperCase()})
              </span>
              <span className="auth-otp-timer" aria-live="polite">
                <Clock3 size={13} aria-hidden="true" />
                {expirySeconds > 0 ? `Expires in ${formatSeconds(expirySeconds)}` : 'Code expired'}
              </span>
            </div>

            {notice && (
              <div
                className={`auth-alert ${
                  noticeType === 'success' ? 'auth-alert--success' : 'auth-alert--info'
                }`}
                role="status"
              >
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
                <label htmlFor="login-otp-input" className="auth-label">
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
                  id="login-otp-input"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  className="auth-input auth-input--otp"
                  placeholder="Enter the verification code sent to your email"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                  autoFocus
                  required
                />
              </div>
              <span className="auth-field-hint">
                Enter the exact one-time code from your email (single-use).
              </span>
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
                  <span>Verifying Code...</span>
                </>
              ) : (
                <>
                  <span>Verify &amp; Open Dashboard</span>
                  <ArrowRight size={17} aria-hidden="true" />
                </>
              )}
              <SparkleEffect bursts={verifyBursts.bursts} />
            </motion.button>

            <div className="auth-secondary-actions">
              <button
                type="button"
                className="auth-text-btn"
                onClick={handleResetToPasswordStep}
              >
                <ArrowLeft size={14} aria-hidden="true" />
                <span>Use another account</span>
              </button>

              <button
                type="button"
                className="auth-text-btn"
                onClick={handleResendOtp}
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
      </AnimatePresence>
    </AuthLayout>
  )
}

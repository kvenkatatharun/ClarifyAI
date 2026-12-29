import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  ArrowRight,
  Eye,
  EyeOff,
  Loader2,
  Lock,
} from 'lucide-react'
import { AuthLayout } from '../components/AuthLayout'
import { SparkleEffect } from '../components/SparkleEffect'
import { useAuth } from '../context/AuthContext'
import { authApi } from '../services/api'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import './AuthPages.css'

function parseRecoveryTokenFromUrl() {
  const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ''))
  const searchParams = new URLSearchParams(window.location.search)

  const errorDescription =
    hashParams.get('error_description') || searchParams.get('error_description') || ''
  const hashType = hashParams.get('type') || searchParams.get('type') || ''
  const accessToken = hashParams.get('access_token') || ''
  const tokenHash = searchParams.get('token_hash') || ''

  if (errorDescription) {
    return { accessToken: '', tokenHash: '', error: errorDescription }
  }

  if (accessToken && (!hashType || hashType === 'recovery')) {
    return { accessToken, tokenHash: '', error: '' }
  }

  if (tokenHash && (!hashType || hashType === 'recovery')) {
    return { accessToken: '', tokenHash, error: '' }
  }

  return {
    accessToken: '',
    tokenHash: '',
    error: 'Missing or expired password reset link. Please request a new reset email.',
  }
}

export function ResetPasswordPage() {
  const shouldReduceMotion = useReducedMotion()
  const navigate = useNavigate()
  const { clearSession } = useAuth()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [recoveryCreds] = useState(() => parseRecoveryTokenFromUrl())
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showNewPassword, setShowNewPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState(() => recoveryCreds.error || '')

  useEffect(() => {
    // Ensure a reset flow never reuses or keeps any dashboard session active
    clearSession()
    if (window.location.hash || window.location.search) {
      window.history.replaceState(null, '', '/reset-password')
    }
  }, [clearSession])

  const hasValidToken = Boolean(recoveryCreds.accessToken || recoveryCreds.tokenHash)

  const handleSubmit = async (event) => {
    event.preventDefault()
    triggerBurst(event)
    setErrorMsg('')

    if (!hasValidToken) {
      setErrorMsg('Reset link is missing or expired. Please request a new one.')
      return
    }
    if (newPassword.length < 8 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setErrorMsg('Password must be at least 8 characters and include at least one letter and one number.')
      return
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg('Passwords do not match.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.resetPassword({
        access_token: recoveryCreds.accessToken || undefined,
        token_hash: recoveryCreds.tokenHash || undefined,
        new_password: newPassword,
        confirm_password: confirmPassword,
      })
      clearSession()
      navigate('/login', {
        replace: true,
        state: {
          notice: res.message || 'Password updated! Please sign in with your new password.',
          noticeType: 'success',
        },
      })
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to reset password. Please request a new reset link.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      eyebrow="Password Reset"
      title="Set a New Password"
      subtitle="Choose a strong new password. After saving, you will sign in again with OTP verification."
      footerNote={
        <>
          Need a fresh reset email?
          <Link to="/forgot-password" className="auth-footer-link">
            Request Reset Link
          </Link>
        </>
      }
    >
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        {errorMsg && (
          <div className="auth-alert auth-alert--error" role="alert">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
        )}

        <div className="auth-field">
          <label htmlFor="reset-new-password" className="auth-label">
            New Password
          </label>
          <div className="auth-input-wrap">
            <span className="auth-input-icon" aria-hidden="true">
              <Lock size={18} />
            </span>
            <input
              id="reset-new-password"
              type={showNewPassword ? 'text' : 'password'}
              className="auth-input auth-input--with-toggle"
              placeholder="At least 8 characters with letters & numbers"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              disabled={!hasValidToken}
              required
            />
            <button
              type="button"
              className="auth-input-toggle"
              onClick={() => setShowNewPassword((prev) => !prev)}
              aria-label={showNewPassword ? 'Hide password' : 'Show password'}
              aria-pressed={showNewPassword}
            >
              {showNewPassword ? (
                <EyeOff size={16} aria-hidden="true" />
              ) : (
                <Eye size={16} aria-hidden="true" />
              )}
            </button>
          </div>
        </div>

        <div className="auth-field">
          <label htmlFor="reset-confirm-password" className="auth-label">
            Confirm New Password
          </label>
          <div className="auth-input-wrap">
            <span className="auth-input-icon" aria-hidden="true">
              <Lock size={18} />
            </span>
            <input
              id="reset-confirm-password"
              type={showConfirmPassword ? 'text' : 'password'}
              className="auth-input auth-input--with-toggle"
              placeholder="Re-enter your new password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              disabled={!hasValidToken}
              required
            />
            <button
              type="button"
              className="auth-input-toggle"
              onClick={() => setShowConfirmPassword((prev) => !prev)}
              aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
              aria-pressed={showConfirmPassword}
            >
              {showConfirmPassword ? (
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
          disabled={submitting || !hasValidToken}
          whileHover={
            shouldReduceMotion || submitting || !hasValidToken ? undefined : { scale: 1.02, y: -1 }
          }
          whileTap={
            shouldReduceMotion || submitting || !hasValidToken ? undefined : { scale: 0.96, y: 1 }
          }
        >
          {submitting ? (
            <>
              <Loader2 size={18} className="spin-icon" aria-hidden="true" />
              <span>Updating Password...</span>
            </>
          ) : (
            <>
              <span>Update Password &amp; Continue to Login</span>
              <ArrowRight size={17} aria-hidden="true" />
            </>
          )}
          <SparkleEffect bursts={bursts} />
        </motion.button>
      </form>
    </AuthLayout>
  )
}

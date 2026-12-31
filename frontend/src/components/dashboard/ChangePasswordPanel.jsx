import { useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  HelpCircle,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  Send,
  ShieldCheck,
} from 'lucide-react'
import { authApi } from '../../services/api'
import '../../pages/AuthPages.css'
import './AccountSettingsPanels.css'

export function ChangePasswordPanel({
  accessToken,
  role,
  primaryEmail,
  onNotificationsChanged,
}) {
  const shouldReduceMotion = useReducedMotion()
  const roleLabel = role === 'developer' ? 'DEVELOPER' : 'CLIENT'

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showCurrent, setShowCurrent] = useState(false)
  const [showNew, setShowNew] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)

  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  // Forgot Current Password state inside Settings
  const [forgotOpen, setForgotOpen] = useState(false)
  const [sendingReset, setSendingReset] = useState(false)
  const [resetError, setResetError] = useState('')
  const [resetSuccess, setResetSuccess] = useState('')

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (submitting) return
    setErrorMsg('')
    setSuccessMsg('')

    if (!currentPassword) {
      setErrorMsg('Please enter your current password.')
      return
    }
    if (newPassword.length < 8 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setErrorMsg(
        'New password must be 8 to 128 characters and include at least one letter and one number.',
      )
      return
    }
    if (newPassword !== confirmPassword) {
      setErrorMsg('New password and confirmation do not match.')
      return
    }
    if (newPassword === currentPassword) {
      setErrorMsg('New password must be different from your current password.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.changeDashboardPassword(accessToken, {
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      })
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setShowCurrent(false)
      setShowNew(false)
      setShowConfirm(false)
      setSuccessMsg(
        res.message ||
          'Your password has been updated and other active sessions were signed out.',
      )
      onNotificationsChanged?.()
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to update password right now.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleSendForgotReset = async () => {
    if (sendingReset) return
    setResetError('')
    setResetSuccess('')
    setSendingReset(true)
    try {
      const res = await authApi.forgotDashboardPassword(accessToken)
      setResetSuccess(
        res.message ||
          'A secure password reset link has been sent to your registered primary email.',
      )
    } catch (err) {
      setResetError(err?.message || 'Unable to send password reset email right now.')
    } finally {
      setSendingReset(false)
    }
  }

  return (
    <motion.section
      className="dash-panel acct-settings-card"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.34 }}
      aria-labelledby="change-password-heading"
    >
      <div className="dash-panel__head" style={{ marginBottom: 0 }}>
        <div className="dash-panel__title-group">
          <span className="dash-panel__icon" aria-hidden="true">
            <KeyRound size={20} />
          </span>
          <div>
            <h2 id="change-password-heading" className="dash-panel__title">
              Change Password
            </h2>
            <p className="dash-panel__subtitle">
              Verify your current password to update credentials via Supabase Auth and automatically sign out all other active sessions.
            </p>
          </div>
        </div>
        <span className="dash-role-pill">{roleLabel} PASSWORD</span>
      </div>

      {successMsg && (
        <div className="auth-alert auth-alert--success" role="status">
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{successMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div className="auth-alert auth-alert--error" role="alert">
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}

      <form className="acct-subcard" onSubmit={handleSubmit} noValidate>
        <div className="auth-field">
          <label htmlFor="settings-current-password" className="auth-label">
            Current Password
          </label>
          <div className="auth-input-wrap">
            <span className="auth-input-icon" aria-hidden="true">
              <Lock size={18} />
            </span>
            <input
              id="settings-current-password"
              type={showCurrent ? 'text' : 'password'}
              className="auth-input auth-input--with-toggle"
              placeholder="Enter your current password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              required
            />
            <button
              type="button"
              className="auth-input-toggle"
              onClick={() => setShowCurrent((prev) => !prev)}
              aria-label={showCurrent ? 'Hide current password' : 'Show current password'}
              aria-pressed={showCurrent}
            >
              {showCurrent ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
            </button>
          </div>
        </div>

        <div className="acct-grid-two">
          <div className="auth-field">
            <label htmlFor="settings-new-password" className="auth-label">
              New Password
            </label>
            <div className="auth-input-wrap">
              <span className="auth-input-icon" aria-hidden="true">
                <KeyRound size={18} />
              </span>
              <input
                id="settings-new-password"
                type={showNew ? 'text' : 'password'}
                className="auth-input auth-input--with-toggle"
                placeholder="At least 8 chars, letters & numbers"
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
              <button
                type="button"
                className="auth-input-toggle"
                onClick={() => setShowNew((prev) => !prev)}
                aria-label={showNew ? 'Hide new password' : 'Show new password'}
                aria-pressed={showNew}
              >
                {showNew ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
              </button>
            </div>
          </div>

          <div className="auth-field">
            <label htmlFor="settings-confirm-password" className="auth-label">
              Confirm New Password
            </label>
            <div className="auth-input-wrap">
              <span className="auth-input-icon" aria-hidden="true">
                <ShieldCheck size={18} />
              </span>
              <input
                id="settings-confirm-password"
                type={showConfirm ? 'text' : 'password'}
                className="auth-input auth-input--with-toggle"
                placeholder="Re-enter your new password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
              />
              <button
                type="button"
                className="auth-input-toggle"
                onClick={() => setShowConfirm((prev) => !prev)}
                aria-label={showConfirm ? 'Hide confirm password' : 'Show confirm password'}
                aria-pressed={showConfirm}
              >
                {showConfirm ? (
                  <EyeOff size={16} aria-hidden="true" />
                ) : (
                  <Eye size={16} aria-hidden="true" />
                )}
              </button>
            </div>
          </div>
        </div>

        <span className="auth-field-hint">
          Your current session remains active when saving here, while other active sessions are signed out and a security notification is emailed to {primaryEmail}.
        </span>

        <div className="acct-actions-row">
          <button
            type="submit"
            className="btn-bubble btn-bubble--navy"
            disabled={submitting}
          >
            {submitting ? (
              <>
                <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                <span>Updating Password...</span>
              </>
            ) : (
              <>
                <Lock size={16} aria-hidden="true" />
                <span>Change Password</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Forgot Password Inside Settings */}
      <div className="acct-forgot-strip">
        <button
          type="button"
          className="acct-forgot-trigger"
          onClick={() => {
            setForgotOpen((prev) => !prev)
            setResetError('')
          }}
          aria-expanded={forgotOpen}
        >
          <HelpCircle size={16} aria-hidden="true" />
          <span>Forgot Current Password?</span>
        </button>
        <span className="auth-field-hint">
          Resets via your registered primary email using ClarifyAI&apos;s Supabase recovery link.
        </span>
      </div>

      {forgotOpen && (
        <div className="acct-forgot-panel" role="region" aria-label="Reset password from settings">
          <p className="acct-forgot-panel__text">
            We will send a secure password-reset link strictly to your{' '}
            <strong>registered primary email ({primaryEmail})</strong> — never to your backup email. Opening that email link takes you to{' '}
            <strong>/reset-password</strong>, signs out active sessions after updating your password, and asks you to sign in again.
          </p>

          {resetSuccess && (
            <div className="auth-alert auth-alert--success" role="status">
              <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
              <span>{resetSuccess}</span>
            </div>
          )}

          {resetError && (
            <div className="auth-alert auth-alert--error" role="alert">
              <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
              <span>{resetError}</span>
            </div>
          )}

          <div className="acct-actions-row">
            <button
              type="button"
              className="btn-bubble btn-bubble--outline"
              onClick={() => setForgotOpen(false)}
            >
              Close
            </button>
            <button
              type="button"
              className="btn-bubble btn-bubble--navy"
              onClick={handleSendForgotReset}
              disabled={sendingReset}
            >
              {sendingReset ? (
                <>
                  <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                  <span>Sending Reset Email...</span>
                </>
              ) : (
                <>
                  <Mail size={16} aria-hidden="true" />
                  <Send size={14} aria-hidden="true" />
                  <span>Send Password Reset Email</span>
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </motion.section>
  )
}

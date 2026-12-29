import { useState } from 'react'
import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { AlertCircle, ArrowRight, CheckCircle2, Loader2, Mail } from 'lucide-react'
import { AuthLayout } from '../components/AuthLayout'
import { SparkleEffect } from '../components/SparkleEffect'
import { authApi } from '../services/api'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import './AuthPages.css'

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

export function ForgotPasswordPage() {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [email, setEmail] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    triggerBurst(event)
    setErrorMsg('')
    setSuccessMsg('')

    const normalizedEmail = email.trim().toLowerCase()
    if (!normalizedEmail || !EMAIL_RE.test(normalizedEmail)) {
      setErrorMsg('Please enter a valid email address.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authApi.forgotPassword({ email: normalizedEmail })
      setSuccessMsg(res.message)
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to process your request right now. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      eyebrow="Account Recovery"
      title="Forgot Your Password?"
      subtitle="Enter your email address and we'll send instructions to reset your password."
      footerNote={
        <>
          Remembered your password?
          <Link to="/login" className="auth-footer-link">
            Back to Login
          </Link>
        </>
      }
    >
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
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

        <div className="auth-field">
          <label htmlFor="forgot-email" className="auth-label">
            Registered Email Address
          </label>
          <div className="auth-input-wrap">
            <span className="auth-input-icon" aria-hidden="true">
              <Mail size={18} />
            </span>
            <input
              id="forgot-email"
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
              <span>Sending Reset Link...</span>
            </>
          ) : (
            <>
              <span>Send Reset Link</span>
              <ArrowRight size={17} aria-hidden="true" />
            </>
          )}
          <SparkleEffect bursts={bursts} />
        </motion.button>
      </form>
    </AuthLayout>
  )
}

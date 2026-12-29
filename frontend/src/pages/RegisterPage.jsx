import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  ArrowRight,
  BriefcaseBusiness,
  Code2,
  Eye,
  EyeOff,
  Loader2,
  Lock,
  Mail,
  User,
} from 'lucide-react'
import { AuthLayout } from '../components/AuthLayout'
import { SparkleEffect } from '../components/SparkleEffect'
import { useAuth } from '../context/AuthContext'
import { ApiError, authApi } from '../services/api'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import './AuthPages.css'

const USERNAME_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{2,29}$/
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

const ROLE_OPTIONS = [
  {
    value: 'client',
    label: 'CLIENT',
    description: 'Create project requests, invite developers, and confirm briefs.',
    Icon: BriefcaseBusiness,
  },
  {
    value: 'developer',
    label: 'DEVELOPER',
    description: 'Accept invitations, clarify requirements, and deliver briefs.',
    Icon: Code2,
  },
]

function validateFields({ role, username, email, password, confirmPassword }) {
  const errors = {}
  const trimmedUsername = username.trim()
  const trimmedEmail = email.trim().toLowerCase()

  if (role !== 'client' && role !== 'developer') {
    errors.role = 'Please select an account type: Client or Developer.'
  }

  if (!trimmedUsername) {
    errors.username = 'Username is required.'
  } else if (!USERNAME_RE.test(trimmedUsername)) {
    errors.username =
      'Use 3 to 30 characters: letters, numbers, underscores, or hyphens (start with letter/number).'
  }

  if (!trimmedEmail) {
    errors.email = 'Email address is required.'
  } else if (!EMAIL_RE.test(trimmedEmail)) {
    errors.email = 'Please enter a valid email address.'
  }

  if (!password) {
    errors.password = 'Password is required.'
  } else if (password.length < 8) {
    errors.password = 'Password must be at least 8 characters long.'
  } else if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    errors.password = 'Password must include at least one letter and one number.'
  }

  if (!confirmPassword) {
    errors.confirm_password = 'Please confirm your password.'
  } else if (password !== confirmPassword) {
    errors.confirm_password = 'Passwords do not match.'
  }

  return errors
}

export function RegisterPage() {
  const shouldReduceMotion = useReducedMotion()
  const navigate = useNavigate()
  const { isAuthenticated, dashboardPath } = useAuth()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [role, setRole] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [fieldErrors, setFieldErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (isAuthenticated && dashboardPath) {
    return <Navigate to={dashboardPath} replace />
  }

  const clearFieldError = (name) => {
    setFieldErrors((prev) => {
      if (!prev[name]) return prev
      const next = { ...prev }
      delete next[name]
      return next
    })
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (submitting) return
    triggerBurst(event)
    setFormError('')

    const clientErrors = validateFields({ role, username, email, password, confirmPassword })
    if (Object.keys(clientErrors).length > 0) {
      setFieldErrors(clientErrors)
      return
    }

    setSubmitting(true)
    try {
      const normalizedEmail = email.trim().toLowerCase()
      const res = await authApi.register({
        role,
        username: username.trim(),
        email: normalizedEmail,
        password,
        confirm_password: confirmPassword,
      })

      const notice = res.welcome_email_sent
        ? 'Account created and welcome email sent! Sign in below with your selected role and OTP.'
        : 'Account created! Sign in below with your selected role and email OTP.'

      navigate('/login', {
        replace: true,
        state: {
          notice,
          noticeType: 'success',
          prefillEmail: normalizedEmail,
          prefillRole: role,
        },
      })
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.data?.field_errors) {
          setFieldErrors(err.data.field_errors)
        }
        setFormError(err.message)
      } else {
        setFormError('Unable to create account right now. Please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      eyebrow="Get Started"
      title="Create Your ClarifyAI Account"
      subtitle="Select your account type to start collaborating between clients and developers."
      footerNote={
        <>
          Already have an account?
          <Link to="/login" className="auth-footer-link">
            Login
          </Link>
        </>
      }
    >
      <form className="auth-form" onSubmit={handleSubmit} noValidate>
        {formError && (
          <div className="auth-alert auth-alert--error" role="alert">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{formError}</span>
          </div>
        )}

        <div className="auth-field">
          <span id="register-role-label" className="auth-label">
            Account Type
          </span>
          <div
            className="auth-role-grid"
            role="radiogroup"
            aria-labelledby="register-role-label"
            aria-describedby={fieldErrors.role ? 'register-role-err' : undefined}
          >
            {ROLE_OPTIONS.map((opt) => {
              const IconComponent = opt.Icon
              const selected = role === opt.value
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  className={`auth-role-card ${selected ? 'auth-role-card--active' : ''}`}
                  onClick={() => {
                    setRole(opt.value)
                    clearFieldError('role')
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
          {fieldErrors.role && (
            <span id="register-role-err" className="auth-field-error">
              {fieldErrors.role}
            </span>
          )}
        </div>

        <div className="auth-field">
          <label htmlFor="register-username" className="auth-label">
            Username
          </label>
          <div
            className={`auth-input-wrap ${fieldErrors.username ? 'auth-input-wrap--error' : ''}`}
          >
            <span className="auth-input-icon" aria-hidden="true">
              <User size={18} />
            </span>
            <input
              id="register-username"
              type="text"
              className="auth-input"
              placeholder="e.g. alex_studio"
              autoComplete="username"
              value={username}
              onChange={(e) => {
                setUsername(e.target.value)
                clearFieldError('username')
              }}
              aria-invalid={Boolean(fieldErrors.username)}
              aria-describedby={fieldErrors.username ? 'register-username-err' : undefined}
              required
            />
          </div>
          {fieldErrors.username && (
            <span id="register-username-err" className="auth-field-error">
              {fieldErrors.username}
            </span>
          )}
        </div>

        <div className="auth-field">
          <label htmlFor="register-email" className="auth-label">
            Email Address
          </label>
          <div className={`auth-input-wrap ${fieldErrors.email ? 'auth-input-wrap--error' : ''}`}>
            <span className="auth-input-icon" aria-hidden="true">
              <Mail size={18} />
            </span>
            <input
              id="register-email"
              type="email"
              className="auth-input"
              placeholder="you@company.com"
              autoComplete="email"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value)
                clearFieldError('email')
              }}
              aria-invalid={Boolean(fieldErrors.email)}
              aria-describedby={fieldErrors.email ? 'register-email-err' : undefined}
              required
            />
          </div>
          {fieldErrors.email && (
            <span id="register-email-err" className="auth-field-error">
              {fieldErrors.email}
            </span>
          )}
        </div>

        <div className="auth-field">
          <label htmlFor="register-password" className="auth-label">
            Password
          </label>
          <div
            className={`auth-input-wrap ${fieldErrors.password ? 'auth-input-wrap--error' : ''}`}
          >
            <span className="auth-input-icon" aria-hidden="true">
              <Lock size={18} />
            </span>
            <input
              id="register-password"
              type={showPassword ? 'text' : 'password'}
              className="auth-input auth-input--with-toggle"
              placeholder="At least 8 characters with letters & numbers"
              autoComplete="new-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value)
                clearFieldError('password')
              }}
              aria-invalid={Boolean(fieldErrors.password)}
              aria-describedby={fieldErrors.password ? 'register-password-err' : undefined}
              required
            />
            <button
              type="button"
              className="auth-input-toggle"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              aria-pressed={showPassword}
            >
              {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
            </button>
          </div>
          {fieldErrors.password && (
            <span id="register-password-err" className="auth-field-error">
              {fieldErrors.password}
            </span>
          )}
        </div>

        <div className="auth-field">
          <label htmlFor="register-confirm-password" className="auth-label">
            Confirm Password
          </label>
          <div
            className={`auth-input-wrap ${
              fieldErrors.confirm_password ? 'auth-input-wrap--error' : ''
            }`}
          >
            <span className="auth-input-icon" aria-hidden="true">
              <Lock size={18} />
            </span>
            <input
              id="register-confirm-password"
              type={showConfirmPassword ? 'text' : 'password'}
              className="auth-input auth-input--with-toggle"
              placeholder="Re-enter your password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => {
                setConfirmPassword(e.target.value)
                clearFieldError('confirm_password')
              }}
              aria-invalid={Boolean(fieldErrors.confirm_password)}
              aria-describedby={
                fieldErrors.confirm_password ? 'register-confirm-err' : undefined
              }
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
          {fieldErrors.confirm_password && (
            <span id="register-confirm-err" className="auth-field-error">
              {fieldErrors.confirm_password}
            </span>
          )}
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
              <span>Creating Account...</span>
            </>
          ) : (
            <>
              <span>Create Account</span>
              <ArrowRight size={17} aria-hidden="true" />
            </>
          )}
          <SparkleEffect bursts={bursts} />
        </motion.button>
      </form>
    </AuthLayout>
  )
}

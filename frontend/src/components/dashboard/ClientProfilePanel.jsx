import { useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  Briefcase,
  Camera,
  CheckCircle2,
  Code2,
  Edit3,
  ExternalLink,
  Globe,
  Loader2,
  Mail,
  MapPin,
  Phone,
  PlayCircle,
  Save,
  ShieldCheck,
  User,
  UserCircle2,
  X,
} from 'lucide-react'
import { SparkleEffect } from '../SparkleEffect'
import { ApiError, authApi } from '../../services/api'
import { useSparkleBursts } from '../../shared/useSparkleBursts'
import '../../pages/AuthPages.css'
import './DeveloperPanels.css'

const BACKGROUND_OPTIONS = [
  'Not Formally Educated',
  'Educated Background',
  'Business Background',
  'Freelancer',
  'Entrepreneur',
  'Student',
  'Teacher',
  'Other',
]

const USERNAME_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{2,29}$/
const PHONE_RE = /^[+\d][\d\s().-]{5,24}$/

const SOCIAL_FIELDS = [
  { key: 'instagram_url', label: 'Instagram URL', placeholder: 'https://instagram.com/username', Icon: Camera },
  { key: 'linkedin_url', label: 'LinkedIn URL', placeholder: 'https://linkedin.com/in/username', Icon: Briefcase },
  { key: 'github_url', label: 'GitHub URL', placeholder: 'https://github.com/username', Icon: Code2 },
  { key: 'portfolio_url', label: 'Portfolio Website', placeholder: 'https://yourwebsite.com', Icon: Globe },
  { key: 'youtube_url', label: 'YouTube URL', placeholder: 'https://youtube.com/@channel', Icon: PlayCircle },
]

function isValidHttpUrl(val) {
  if (!val) return true
  try {
    const parsed = new URL(val)
    return (
      (parsed.protocol === 'http:' || parsed.protocol === 'https:') &&
      Boolean(parsed.hostname) &&
      (parsed.hostname.includes('.') || parsed.hostname === 'localhost')
    )
  } catch {
    return false
  }
}

function formatDateTime(isoString) {
  if (!isoString) return 'Just verified'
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

export function ClientProfilePanel({
  accessToken,
  profileFallback,
  verifiedAt,
  onProfileUpdated,
  onOpenSettings,
}) {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [loading, setLoading] = useState(true)
  const [schemaReady, setSchemaReady] = useState(true)
  const [editing, setEditing] = useState(false)
  const [saving, setSaving] = useState(false)

  // Standalone quick Username edit modal/inline state
  const [editingUsernameOnly, setEditingUsernameOnly] = useState(false)
  const [usernameDraft, setUsernameDraft] = useState('')
  const [savingUsername, setSavingUsername] = useState(false)

  const [profile, setProfile] = useState({
    username: profileFallback?.username || '',
    email: profileFallback?.email || '',
    full_name: '',
    phone_number: '',
    residential_address: '',
    background_occupation: '',
    background_other_details: '',
    instagram_url: '',
    linkedin_url: '',
    github_url: '',
    portfolio_url: '',
    youtube_url: '',
    created_at: profileFallback?.created_at || null,
    verified_at: verifiedAt || null,
  })

  const [form, setForm] = useState(profile)
  const [errorMsg, setErrorMsg] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  useEffect(() => {
    if (!accessToken) return undefined
    let cancelled = false
    authApi
      .getClientProfile(accessToken)
      .then((res) => {
        if (cancelled) return
        const p = res.profile || {}
        const merged = {
          username: p.username || profileFallback?.username || '',
          email: p.email || profileFallback?.email || '',
          full_name: p.full_name || '',
          phone_number: p.phone_number || '',
          residential_address: p.residential_address || '',
          background_occupation: p.background_occupation || '',
          background_other_details: p.background_other_details || '',
          instagram_url: p.instagram_url || '',
          linkedin_url: p.linkedin_url || '',
          github_url: p.github_url || '',
          portfolio_url: p.portfolio_url || '',
          youtube_url: p.youtube_url || '',
          created_at: p.created_at || profileFallback?.created_at || null,
          verified_at: p.verified_at || verifiedAt || null,
        }
        setProfile(merged)
        setForm(merged)
        setUsernameDraft(merged.username)
        setSchemaReady(res.schema_ready !== false)
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setErrorMsg(err?.message || 'Unable to load client profile right now.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accessToken, profileFallback?.created_at, profileFallback?.email, profileFallback?.username, verifiedAt])

  const startEditingAll = () => {
    setForm(profile)
    setEditingUsernameOnly(false)
    setErrorMsg('')
    setSuccessMsg('')
    setEditing(true)
  }

  const cancelEditingAll = () => {
    setForm(profile)
    setEditing(false)
    setErrorMsg('')
  }

  const handleSaveUsernameOnly = async () => {
    const cleaned = usernameDraft.trim()
    setErrorMsg('')
    setSuccessMsg('')
    if (!USERNAME_RE.test(cleaned)) {
      setErrorMsg(
        'Username must be 3 to 30 characters and use only letters, numbers, underscores, or hyphens (starting with a letter or number).',
      )
      return
    }
    if (cleaned === profile.username) {
      setEditingUsernameOnly(false)
      return
    }
    setSavingUsername(true)
    try {
      const res = await authApi.updateAccountUsername(accessToken, cleaned)
      const updatedName = res.username || cleaned
      setProfile((prev) => ({ ...prev, username: updatedName }))
      setForm((prev) => ({ ...prev, username: updatedName }))
      setEditingUsernameOnly(false)
      setSuccessMsg(res.message || `Username updated to ${updatedName}.`)
      onProfileUpdated?.(res.user || { username: updatedName })
    } catch (err) {
      setErrorMsg(err?.message || 'Could not update username right now.')
    } finally {
      setSavingUsername(false)
    }
  }

  const handleSaveAll = async (e) => {
    e.preventDefault()
    if (saving) return
    triggerBurst(e)
    setErrorMsg('')
    setSuccessMsg('')

    const cleanedUsername = form.username.trim()
    if (!USERNAME_RE.test(cleanedUsername)) {
      setErrorMsg(
        'Username must be 3 to 30 characters using only letters, numbers, underscores, or hyphens (starting with a letter or number).',
      )
      return
    }
    const cleanedPhone = form.phone_number.trim()
    if (cleanedPhone && !PHONE_RE.test(cleanedPhone)) {
      setErrorMsg('Please enter a valid phone number (e.g. +91 98765 43210).')
      return
    }
    if (form.background_occupation === 'Other' && !form.background_other_details.trim()) {
      setErrorMsg('Please specify details for your Background / Occupation.')
      return
    }
    for (const item of SOCIAL_FIELDS) {
      const rawUrl = (form[item.key] || '').trim()
      if (rawUrl && !isValidHttpUrl(rawUrl)) {
        setErrorMsg(`${item.label} must start with http:// or https:// and include a valid website domain.`)
        return
      }
    }

    setSaving(true)
    try {
      const res = await authApi.updateClientProfile(accessToken, {
        username: cleanedUsername,
        full_name: form.full_name.trim(),
        phone_number: cleanedPhone,
        residential_address: form.residential_address.trim(),
        background_occupation: form.background_occupation,
        background_other_details:
          form.background_occupation === 'Other' ? form.background_other_details.trim() : '',
        instagram_url: form.instagram_url.trim(),
        linkedin_url: form.linkedin_url.trim(),
        github_url: form.github_url.trim(),
        portfolio_url: form.portfolio_url.trim(),
        youtube_url: form.youtube_url.trim(),
      })

      const p = res.profile || {}
      const updated = {
        ...profile,
        username: p.username || cleanedUsername,
        email: p.email || profile.email,
        full_name: p.full_name || '',
        phone_number: p.phone_number || '',
        residential_address: p.residential_address || '',
        background_occupation: p.background_occupation || '',
        background_other_details: p.background_other_details || '',
        instagram_url: p.instagram_url || '',
        linkedin_url: p.linkedin_url || '',
        github_url: p.github_url || '',
        portfolio_url: p.portfolio_url || '',
        youtube_url: p.youtube_url || '',
      }
      setProfile(updated)
      setForm(updated)
      setUsernameDraft(updated.username)
      setSchemaReady(true)
      setEditing(false)
      setSuccessMsg(res.message || 'Client profile updated successfully!')
      onProfileUpdated?.(res.user || { username: updated.username })
    } catch (err) {
      if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
        setSchemaReady(false)
      }
      setErrorMsg(err?.message || 'Unable to save client profile.')
    } finally {
      setSaving(false)
    }
  }

  const backgroundLabel = profile.background_occupation
    ? profile.background_occupation === 'Other' && profile.background_other_details
      ? `Other — ${profile.background_other_details}`
      : profile.background_occupation
    : 'Not selected yet'

  if (loading) {
    return (
      <div className="dash-loading-card" role="status" aria-live="polite">
        <Loader2 size={22} className="spin-icon" aria-hidden="true" />
        <span>Loading your ClarifyAI client profile...</span>
      </div>
    )
  }

  return (
    <motion.section
      className="dash-panel"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="client-profile-heading"
    >
      <div className="dash-panel__head">
        <div className="dash-panel__title-group">
          <span className="dash-panel__icon" aria-hidden="true">
            <UserCircle2 size={20} />
          </span>
          <div>
            <h2 id="client-profile-heading" className="dash-panel__title">
              My Profile
            </h2>
            <p className="dash-panel__subtitle">
              Keep your personal details, background, and links up to date so invited developers understand who they are building for.
            </p>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span className="dash-role-pill">CLIENT</span>
          {!editing && (
            <button
              type="button"
              className="btn-bubble btn-bubble--navy"
              onClick={startEditingAll}
            >
              <Edit3 size={15} aria-hidden="true" />
              <span>Edit Profile</span>
            </button>
          )}
        </div>
      </div>

      {!schemaReady && (
        <div className="auth-alert auth-alert--info" role="status" style={{ marginBottom: 16 }}>
          <ShieldCheck size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>
            Run <strong>backend/phase9_profile_enhancement_migration.sql</strong> in Supabase SQL Editor to store new Client Profile fields (Username editing works right away).
          </span>
        </div>
      )}

      {errorMsg && (
        <div className="auth-alert auth-alert--error" role="alert" style={{ marginBottom: 16 }}>
          <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div className="auth-alert auth-alert--success" role="status" style={{ marginBottom: 16 }}>
          <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
          <span>{successMsg}</span>
        </div>
      )}

      {editing ? (
        <form className="dev-form" onSubmit={handleSaveAll} noValidate>
          <div className="dev-subpanel">
            <h3 className="dev-subpanel__title">
              <User size={17} aria-hidden="true" />
              <span>A. Personal Information</span>
            </h3>

            <div className="dev-two-col">
              <div className="dev-field">
                <label htmlFor="client-prof-username" className="dev-label">
                  Username *
                </label>
                <input
                  id="client-prof-username"
                  type="text"
                  className="dev-input"
                  value={form.username}
                  onChange={(e) => setForm((prev) => ({ ...prev, username: e.target.value }))}
                  maxLength={30}
                  required
                />
                <span className="dev-hint">3–30 chars (letters, numbers, _ or -). Must be unique.</span>
              </div>

              <div className="dev-field">
                <label htmlFor="client-prof-fullname" className="dev-label">
                  Full Name
                </label>
                <input
                  id="client-prof-fullname"
                  type="text"
                  className="dev-input"
                  placeholder="Enter your full name"
                  value={form.full_name}
                  onChange={(e) => setForm((prev) => ({ ...prev, full_name: e.target.value }))}
                  maxLength={120}
                />
              </div>
            </div>

            <div className="dev-two-col">
              <div className="dev-field">
                <label htmlFor="client-prof-phone" className="dev-label">
                  Phone Number
                </label>
                <input
                  id="client-prof-phone"
                  type="tel"
                  className="dev-input"
                  placeholder="e.g. +91 98765 43210"
                  value={form.phone_number}
                  onChange={(e) => setForm((prev) => ({ ...prev, phone_number: e.target.value }))}
                  maxLength={30}
                />
              </div>

              <div className="dev-field">
                <label className="dev-label">Registered Email Address (Verified)</label>
                <div className="dev-input" style={{ opacity: 0.85, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <span style={{ wordBreak: 'break-all' }}>{profile.email}</span>
                  <button
                    type="button"
                    className="proj-tab-btn"
                    style={{ padding: '4px 10px', fontSize: '0.75rem', flexShrink: 0 }}
                    onClick={() => onOpenSettings?.()}
                  >
                    Manage in Settings
                  </button>
                </div>
              </div>
            </div>

            <div className="dev-field">
              <label htmlFor="client-prof-address" className="dev-label">
                Present Residential Address
              </label>
              <textarea
                id="client-prof-address"
                rows={2}
                className="dev-input dev-textarea"
                placeholder="Street, area, city, state, postal code"
                value={form.residential_address}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, residential_address: e.target.value }))
                }
                maxLength={500}
              />
            </div>
          </div>

          <div className="dev-subpanel">
            <h3 className="dev-subpanel__title">
              <Briefcase size={17} aria-hidden="true" />
              <span>B. Background / Occupation</span>
            </h3>

            <div className="dev-two-col">
              <div className="dev-field">
                <label htmlFor="client-prof-background" className="dev-label">
                  Background / Occupation
                </label>
                <select
                  id="client-prof-background"
                  className="dev-input"
                  value={form.background_occupation}
                  onChange={(e) => {
                    const nextBg = e.target.value
                    setForm((prev) => ({
                      ...prev,
                      background_occupation: nextBg,
                      background_other_details:
                        nextBg === 'Other' ? prev.background_other_details : '',
                    }))
                  }}
                >
                  <option value="">Select your background...</option>
                  {BACKGROUND_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>
              </div>

              {form.background_occupation === 'Other' && (
                <div className="dev-field">
                  <label htmlFor="client-prof-background-other" className="dev-label">
                    Specify Your Background / Occupation *
                  </label>
                  <input
                    id="client-prof-background-other"
                    type="text"
                    className="dev-input"
                    placeholder="e.g. Sweet Shop Owner, Healthcare Consultant..."
                    value={form.background_other_details}
                    onChange={(e) =>
                      setForm((prev) => ({
                        ...prev,
                        background_other_details: e.target.value,
                      }))
                    }
                    maxLength={200}
                    required
                  />
                </div>
              )}
            </div>
          </div>

          <div className="dev-subpanel">
            <h3 className="dev-subpanel__title">
              <Globe size={17} aria-hidden="true" />
              <span>C. Social &amp; Professional Links (Optional)</span>
            </h3>

            <div className="dev-two-col">
              {SOCIAL_FIELDS.map((item) => {
                const IconComponent = item.Icon
                return (
                  <div key={item.key} className="dev-field">
                    <label htmlFor={`client-${item.key}`} className="dev-label">
                      <IconComponent
                        size={14}
                        style={{ verticalAlign: '-2px', marginRight: 6 }}
                        aria-hidden="true"
                      />
                      {item.label}
                    </label>
                    <input
                      id={`client-${item.key}`}
                      type="url"
                      className="dev-input"
                      placeholder={item.placeholder}
                      value={form[item.key]}
                      onChange={(e) =>
                        setForm((prev) => ({ ...prev, [item.key]: e.target.value }))
                      }
                      maxLength={300}
                    />
                  </div>
                )
              })}
            </div>
          </div>

          <div className="proj-form-actions">
            <button
              type="button"
              className="btn-bubble btn-bubble--outline"
              onClick={cancelEditingAll}
              disabled={saving}
            >
              <X size={15} aria-hidden="true" />
              <span>Cancel</span>
            </button>
            <motion.button
              type="submit"
              className="btn-bubble btn-bubble--navy btn-sparkle-host"
              disabled={saving}
              whileHover={shouldReduceMotion || saving ? undefined : { scale: 1.02, y: -1 }}
              whileTap={shouldReduceMotion || saving ? undefined : { scale: 0.96, y: 1 }}
            >
              <SparkleEffect bursts={bursts} />
              {saving ? (
                <>
                  <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                  <span>Saving Profile...</span>
                </>
              ) : (
                <>
                  <Save size={16} aria-hidden="true" />
                  <span>Save Client Profile</span>
                </>
              )}
            </motion.button>
          </div>
        </form>
      ) : (
        <div className="dev-form">
          <dl className="dash-profile-list">
            <div className="dash-profile-row">
              <dt>Username</dt>
              <dd>
                {editingUsernameOnly ? (
                  <div className="dev-username-edit-row">
                    <input
                      type="text"
                      className="dev-input dev-username-input"
                      value={usernameDraft}
                      onChange={(e) => setUsernameDraft(e.target.value)}
                      maxLength={30}
                      aria-label="Edit client username"
                      autoFocus
                    />
                    <button
                      type="button"
                      className="proj-tab-btn proj-tab-btn--active"
                      onClick={handleSaveUsernameOnly}
                      disabled={savingUsername}
                    >
                      {savingUsername ? 'Saving...' : 'Save'}
                    </button>
                    <button
                      type="button"
                      className="proj-tab-btn"
                      onClick={() => {
                        setUsernameDraft(profile.username)
                        setEditingUsernameOnly(false)
                      }}
                      disabled={savingUsername}
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <span>{profile.username}</span>
                    <button
                      type="button"
                      className="proj-tab-btn"
                      style={{ padding: '4px 10px', fontSize: '0.75rem' }}
                      onClick={() => {
                        setUsernameDraft(profile.username)
                        setEditingUsernameOnly(true)
                        setErrorMsg('')
                        setSuccessMsg('')
                      }}
                    >
                      <Edit3 size={12} style={{ marginRight: 4, verticalAlign: '-1px' }} aria-hidden="true" />
                      Edit Username
                    </button>
                  </div>
                )}
              </dd>
            </div>

            <div className="dash-profile-row">
              <dt>Full Name</dt>
              <dd>{profile.full_name || 'Not added yet'}</dd>
            </div>

            <div className="dash-profile-row">
              <dt>Registered Email Address</dt>
              <dd>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <span>
                    <Mail size={13} style={{ marginRight: 5, verticalAlign: '-2px' }} aria-hidden="true" />
                    {profile.email}
                  </span>
                  <button
                    type="button"
                    className="proj-tab-btn"
                    style={{ padding: '4px 10px', fontSize: '0.75rem' }}
                    onClick={() => onOpenSettings?.()}
                  >
                    Email Services
                  </button>
                </div>
              </dd>
            </div>

            <div className="dash-profile-row">
              <dt>Phone Number</dt>
              <dd>
                <Phone size={13} style={{ marginRight: 5, verticalAlign: '-2px' }} aria-hidden="true" />
                {profile.phone_number || 'Not added yet'}
              </dd>
            </div>

            <div className="dash-profile-row">
              <dt>Background / Occupation</dt>
              <dd>
                <Briefcase size={13} style={{ marginRight: 5, verticalAlign: '-2px' }} aria-hidden="true" />
                {backgroundLabel}
              </dd>
            </div>

            <div className="dash-profile-row">
              <dt>Present Residential Address</dt>
              <dd>
                <MapPin size={13} style={{ marginRight: 5, verticalAlign: '-2px' }} aria-hidden="true" />
                {profile.residential_address || 'Not added yet'}
              </dd>
            </div>

            <div className="dash-profile-row">
              <dt>Assigned Role (Read-Only)</dt>
              <dd>CLIENT</dd>
            </div>

            <div className="dash-profile-row">
              <dt>Account Created / OTP Verified (IST)</dt>
              <dd>
                {formatDateTime(profile.created_at)} • Verified {formatDateTime(profile.verified_at)}
              </dd>
            </div>
          </dl>

          <div className="dev-subpanel">
            <h3 className="dev-subpanel__title">
              <Globe size={17} aria-hidden="true" />
              <span>Social &amp; Professional Links</span>
            </h3>
            {SOCIAL_FIELDS.some((item) => Boolean(profile[item.key])) ? (
              <div className="client-social-pills">
                {SOCIAL_FIELDS.filter((item) => Boolean(profile[item.key])).map((item) => {
                  const IconComponent = item.Icon
                  return (
                    <a
                      key={item.key}
                      href={profile[item.key]}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="client-social-pill"
                    >
                      <IconComponent size={14} aria-hidden="true" />
                      <span>{item.label}</span>
                      <ExternalLink size={12} aria-hidden="true" />
                    </a>
                  )
                })}
              </div>
            ) : (
              <p className="dev-hint">
                No social or portfolio links added yet. Click <strong>Edit Profile</strong> to add optional Instagram, LinkedIn, GitHub, Portfolio, or YouTube links.
              </p>
            )}
          </div>
        </div>
      )}
    </motion.section>
  )
}

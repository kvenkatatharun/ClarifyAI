import { useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  Briefcase,
  Camera,
  CheckCircle2,
  Edit3,
  ExternalLink,
  Eye,
  EyeOff,
  Globe,
  Loader2,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react'
import { SparkleEffect } from '../SparkleEffect'
import { ApiError, authApi } from '../../services/api'
import { useSparkleBursts } from '../../shared/useSparkleBursts'
import './DeveloperPanels.css'

const EXPERIENCE_LEVELS = ['Junior', 'Mid-Level', 'Senior', 'Lead', 'Principal']

const VISIBILITY_FIELDS = [
  { key: 'avatar', label: 'Profile Picture' },
  { key: 'headline', label: 'Headline' },
  { key: 'about', label: 'About / Bio' },
  { key: 'experience_level', label: 'Experience Level' },
  { key: 'specialization', label: 'Specialization' },
  { key: 'languages', label: 'Programming Languages' },
  { key: 'frameworks', label: 'Frameworks' },
  { key: 'tools', label: 'Tools' },
  { key: 'skills', label: 'Skills' },
  { key: 'experience', label: 'Previous Experience' },
  { key: 'github', label: 'GitHub Link' },
  { key: 'linkedin', label: 'LinkedIn Link' },
  { key: 'portfolio', label: 'Portfolio Website' },
  { key: 'stats', label: 'Public Project Stats' },
]

const EMPTY_VISIBILITY = {
  avatar: true,
  headline: true,
  about: true,
  experience_level: true,
  specialization: true,
  languages: true,
  frameworks: true,
  tools: true,
  skills: true,
  experience: true,
  github: true,
  linkedin: true,
  portfolio: true,
  stats: true,
}

function TagInputField({ id, label, placeholder, items, onChange }) {
  const [draft, setDraft] = useState('')

  const addTag = () => {
    const cleaned = draft.trim()
    if (!cleaned) return
    const exists = items.some((item) => item.toLowerCase() === cleaned.toLowerCase())
    if (!exists) {
      onChange([...items, cleaned])
    }
    setDraft('')
  }

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' || event.key === ',') {
      event.preventDefault()
      addTag()
    }
  }

  return (
    <div className="dev-field">
      <label htmlFor={id} className="dev-label">
        {label}
      </label>
      <div className="dev-tag-input-row">
        <input
          id={id}
          type="text"
          className="dev-input"
          placeholder={placeholder}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
        />
        <button type="button" className="dev-tag-add-btn" onClick={addTag}>
          <Plus size={16} aria-hidden="true" />
          <span>Add</span>
        </button>
      </div>
      {items.length > 0 ? (
        <div className="dev-chip-list">
          {items.map((item) => (
            <span key={item} className="dev-chip">
              <span>{item}</span>
              <button
                type="button"
                className="dev-chip__remove"
                onClick={() => onChange(items.filter((t) => t !== item))}
                aria-label={`Remove ${item}`}
              >
                <X size={12} aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      ) : (
        <span className="dev-hint">No items added yet.</span>
      )}
    </div>
  )
}

const USERNAME_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{2,29}$/

export function DeveloperProfileEditor({ accessToken, username, onUsernameUpdated }) {
  const shouldReduceMotion = useReducedMotion()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [uploadingAvatar, setUploadingAvatar] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [successMsg, setSuccessMsg] = useState('')
  const [schemaMissing, setSchemaMissing] = useState(false)
  const [showPublicPreview, setShowPublicPreview] = useState(false)

  const [editableUsername, setEditableUsername] = useState(username || '')
  const [editingUsername, setEditingUsername] = useState(false)
  const [usernameDraft, setUsernameDraft] = useState(username || '')
  const [savingUsername, setSavingUsername] = useState(false)

  const [avatarUrl, setAvatarUrl] = useState(null)
  const [hasAvatar, setHasAvatar] = useState(false)
  const [headline, setHeadline] = useState('')
  const [about, setAbout] = useState('')
  const [experienceLevel, setExperienceLevel] = useState('')
  const [specialization, setSpecialization] = useState('')
  const [currentCompany, setCurrentCompany] = useState('')
  const [cityName, setCityName] = useState('')
  const [presentAddress, setPresentAddress] = useState('')
  const [languages, setLanguages] = useState([])
  const [frameworks, setFrameworks] = useState([])
  const [tools, setTools] = useState([])
  const [skills, setSkills] = useState([])
  const [experience, setExperience] = useState([])
  const [portfolioLinks, setPortfolioLinks] = useState({
    github: '',
    linkedin: '',
    portfolio: '',
  })
  const [isListed, setIsListed] = useState(true)
  const [visibility, setVisibility] = useState(EMPTY_VISIBILITY)
  const [stats, setStats] = useState({
    total_assigned_projects: 0,
    completed_projects: 0,
    pending_projects: 0,
    active_projects: 0,
    cancelled_projects: 0,
  })
  const [publicPreview, setPublicPreview] = useState(null)

  useEffect(() => {
    let cancelled = false
    authApi
      .getDeveloperProfile(accessToken)
      .then((res) => {
        if (cancelled) return
        const p = res.profile || {}
        setEditableUsername((prev) => p.username || prev)
        setUsernameDraft((prev) => p.username || prev)
        setAvatarUrl(p.avatar_url || null)
        setHasAvatar(Boolean(p.has_avatar))
        setHeadline(p.headline || '')
        setAbout(p.about || '')
        setExperienceLevel(p.experience_level || '')
        setSpecialization(p.specialization || '')
        setCurrentCompany(p.current_company || '')
        setCityName(p.city_name || '')
        setPresentAddress(p.present_address || '')
        setLanguages(p.languages || [])
        setFrameworks(p.frameworks || [])
        setTools(p.tools || [])
        setSkills(p.skills || [])
        setExperience(
          (p.experience || []).map((item) => ({
            ...item,
            technologiesInput: (item.technologies || []).join(', '),
          })),
        )
        setPortfolioLinks({
          github: p.portfolio_links?.github || '',
          linkedin: p.portfolio_links?.linkedin || '',
          portfolio: p.portfolio_links?.portfolio || '',
        })
        setIsListed(p.is_listed !== undefined ? Boolean(p.is_listed) : true)
        setVisibility({ ...EMPTY_VISIBILITY, ...(p.visibility_settings || {}) })
        setStats(
          p.stats || {
            total_assigned_projects: 0,
            completed_projects: 0,
            pending_projects: 0,
            active_projects: 0,
            cancelled_projects: 0,
          },
        )
        setPublicPreview(res.public_preview || null)
        setSchemaMissing(false)
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        if (err instanceof ApiError && err.data?.code === 'SCHEMA_MISSING') {
          setSchemaMissing(true)
        }
        setErrorMsg(err?.message || 'Unable to load developer profile.')
        setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [accessToken])

  const handleAvatarChange = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || uploadingAvatar) return

    setErrorMsg('')
    setSuccessMsg('')
    setUploadingAvatar(true)
    try {
      const res = await authApi.uploadDeveloperAvatar(accessToken, file)
      setAvatarUrl(res.avatar_url || null)
      setHasAvatar(Boolean(res.has_avatar))
      setSuccessMsg(res.message || 'Profile picture updated.')
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to upload profile picture.')
    } finally {
      setUploadingAvatar(false)
    }
  }

  const handleAvatarRemove = async () => {
    if (uploadingAvatar || !hasAvatar) return
    setErrorMsg('')
    setSuccessMsg('')
    setUploadingAvatar(true)
    try {
      const res = await authApi.deleteDeveloperAvatar(accessToken)
      setAvatarUrl(null)
      setHasAvatar(false)
      setSuccessMsg(res.message || 'Profile picture removed.')
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to remove profile picture.')
    } finally {
      setUploadingAvatar(false)
    }
  }

  const handleAddExperience = () => {
    setExperience((prev) => [
      ...prev,
      {
        project_name: '',
        role: '',
        technologiesInput: '',
        description: '',
        outcome: '',
        link_url: '',
      },
    ])
  }

  const handleExpFieldChange = (index, field, value) => {
    setExperience((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item)),
    )
  }

  const handleRemoveExperience = (index) => {
    setExperience((prev) => prev.filter((_, idx) => idx !== index))
  }

  const handleToggleVisibility = async (key) => {
    const nextVis = { ...visibility, [key]: !visibility[key] }
    setVisibility(nextVis)
    try {
      const res = await authApi.updateDeveloperVisibility(accessToken, {
        visibility_settings: nextVis,
        is_listed: isListed,
      })
      setPublicPreview(res.public_preview || null)
    } catch (err) {
      setVisibility(visibility)
      setErrorMsg(err?.message || 'Could not update visibility setting.')
    }
  }

  const handleToggleListed = async () => {
    const nextListed = !isListed
    setIsListed(nextListed)
    try {
      const res = await authApi.updateDeveloperVisibility(accessToken, {
        is_listed: nextListed,
        visibility_settings: visibility,
      })
      setPublicPreview(res.public_preview || null)
    } catch (err) {
      setIsListed(isListed)
      setErrorMsg(err?.message || 'Could not update directory listing visibility.')
    }
  }

  const handleSaveUsernameOnly = async () => {
    const cleaned = usernameDraft.trim()
    setErrorMsg('')
    setSuccessMsg('')
    if (!USERNAME_RE.test(cleaned)) {
      setErrorMsg(
        'Username must be 3 to 30 characters using only letters, numbers, underscores, or hyphens (starting with a letter or number).',
      )
      return
    }
    if (cleaned === editableUsername) {
      setEditingUsername(false)
      return
    }
    setSavingUsername(true)
    try {
      const res = await authApi.updateAccountUsername(accessToken, cleaned)
      const nextName = res.username || cleaned
      setEditableUsername(nextName)
      setUsernameDraft(nextName)
      setEditingUsername(false)
      setSuccessMsg(res.message || `Username updated to ${nextName}.`)
      onUsernameUpdated?.(res.user || { username: nextName })
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to update username.')
    } finally {
      setSavingUsername(false)
    }
  }

  const handleSave = async (event) => {
    event.preventDefault()
    if (saving) return
    triggerBurst(event)
    setErrorMsg('')
    setSuccessMsg('')

    const cleanedUsername = editableUsername.trim()
    if (!USERNAME_RE.test(cleanedUsername)) {
      setErrorMsg(
        'Username must be 3 to 30 characters using only letters, numbers, underscores, or hyphens (starting with a letter or number).',
      )
      return
    }

    setSaving(true)

    const formattedExperience = experience.map((item) => ({
      project_name: item.project_name || '',
      role: item.role || '',
      description: item.description || '',
      outcome: item.outcome || '',
      link_url: item.link_url || '',
      technologies: (item.technologiesInput || '')
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean),
    }))

    try {
      const res = await authApi.updateDeveloperProfile(accessToken, {
        username: cleanedUsername,
        headline,
        about,
        experience_level: experienceLevel,
        specialization,
        current_company: currentCompany,
        city_name: cityName,
        present_address: presentAddress,
        languages,
        frameworks,
        tools,
        skills,
        experience: formattedExperience,
        portfolio_links: portfolioLinks,
        is_listed: isListed,
        visibility_settings: visibility,
      })
      const p = res.profile || {}
      const savedName = p.username || cleanedUsername
      setEditableUsername(savedName)
      setUsernameDraft(savedName)
      setCurrentCompany(p.current_company || '')
      setCityName(p.city_name || '')
      setPresentAddress(p.present_address || '')
      setLanguages(p.languages || [])
      setFrameworks(p.frameworks || [])
      setTools(p.tools || [])
      setSkills(p.skills || [])
      setStats(
        p.stats || {
          total_assigned_projects: 0,
          completed_projects: 0,
          pending_projects: 0,
          active_projects: 0,
          cancelled_projects: 0,
        },
      )
      setPublicPreview(res.public_preview || null)
      setSuccessMsg(res.message || 'Developer profile saved!')
      onUsernameUpdated?.(res.user || { username: savedName })
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to save developer profile.')
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="dash-loading-card" role="status" aria-live="polite">
        <Loader2 size={22} className="spin-icon" aria-hidden="true" />
        <span>Loading your developer profile...</span>
      </div>
    )
  }

  return (
    <motion.section
      className="dev-profile-wrap"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="dev-profile-heading"
    >
      <div className="dash-panel">
        <div className="dash-panel__head">
          <div>
            <h2 id="dev-profile-heading" className="dash-panel__title">
              My Developer Profile
            </h2>
            <p className="dash-panel__subtitle">
              Customize your skills, experience, portfolio links, and choose exactly which fields clients can see in Find Developers.
            </p>
          </div>
          <button
            type="button"
            className="dev-preview-toggle"
            onClick={() => setShowPublicPreview((prev) => !prev)}
          >
            {showPublicPreview ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
            <span>{showPublicPreview ? 'Hide Public Preview' : 'Preview Public View'}</span>
          </button>
        </div>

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

        {schemaMissing ? (
          <div className="dash-empty-box">
            <ShieldCheck size={24} aria-hidden="true" />
            <strong>Phase 2 Database Migration Required</strong>
            <p>
              Run the Phase 2 SQL migration in Supabase SQL Editor, then refresh this page to enable developer profile editing.
            </p>
          </div>
        ) : (
          <>
            {/* Live Database Developer Profile & Dynamic Project Stats Summary */}
            <div className="dev-summary-card" aria-label="Developer profile summary and live statistics">
              <div className="dev-summary-card__identity">
                <div className="dev-avatar-circle">
                  {avatarUrl ? (
                    <img src={avatarUrl} alt={`${editableUsername || username} profile`} />
                  ) : (
                    <span>{(editableUsername || username).slice(0, 1).toUpperCase()}</span>
                  )}
                </div>
                <div className="dev-summary-card__info">
                  <div className="dev-summary-card__name-row">
                    <h3>{editableUsername || username}</h3>
                    {experienceLevel && <span className="dev-level-pill">{experienceLevel}</span>}
                    {specialization && (
                      <span className="dev-chip dev-chip--orange">{specialization}</span>
                    )}
                  </div>
                  <p className="dev-summary-card__role">
                    {headline || 'Add your professional role / headline below'}
                  </p>
                  {about && <p className="dev-summary-card__bio">{about}</p>}
                  {(skills.length > 0 || languages.length > 0 || frameworks.length > 0 || tools.length > 0) && (
                    <div className="dev-chip-list" style={{ marginTop: 8 }}>
                      {[...skills, ...languages, ...frameworks, ...tools].slice(0, 12).map((tag) => (
                        <span key={tag} className="dev-chip dev-chip--blue">
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div className="dev-stats-strip" aria-label="Live Supabase project statistics">
                <div className="dev-stat-tile">
                  <span>Total Assigned</span>
                  <strong>{stats.total_assigned_projects ?? 0}</strong>
                </div>
                <div className="dev-stat-tile dev-stat-tile--green">
                  <span>Completed</span>
                  <strong>{stats.completed_projects ?? 0}</strong>
                </div>
                <div className="dev-stat-tile dev-stat-tile--orange">
                  <span>Active Work</span>
                  <strong>{stats.active_projects ?? 0}</strong>
                </div>
                <div className="dev-stat-tile">
                  <span>Pending Start</span>
                  <strong>{stats.pending_projects ?? 0}</strong>
                </div>
                <div className="dev-stat-tile dev-stat-tile--red">
                  <span>Cancelled</span>
                  <strong>{stats.cancelled_projects ?? 0}</strong>
                </div>
              </div>
            </div>

            {showPublicPreview && (
              <div className="dev-public-preview-box">
                <div className="dev-public-preview-box__head">
                  <strong>Public Directory Preview</strong>
                  <span className="dash-role-pill dash-role-pill--sm">
                    {isListed ? 'Listed to Clients' : 'Hidden from Directory'}
                  </span>
                </div>
                {!isListed || !publicPreview ? (
                  <p className="dev-hint">
                    Your profile is currently unlisted and will not appear in Client Find Developers search results.
                  </p>
                ) : (
                  <div className="dev-preview-summary">
                    <div className="dev-preview-summary__top">
                      <span className="dev-avatar-circle dev-avatar-circle--sm">
                        {publicPreview.avatar_url ? (
                          <img src={publicPreview.avatar_url} alt={`${username} avatar`} />
                        ) : (
                          username.slice(0, 1).toUpperCase()
                        )}
                      </span>
                      <div>
                        <div className="dev-preview-summary__name">{publicPreview.username}</div>
                        <div className="dev-preview-summary__sub">
                          {publicPreview.headline || 'Headline hidden or empty'}
                          {publicPreview.experience_level ? ` • ${publicPreview.experience_level}` : ''}
                        </div>
                      </div>
                    </div>
                    <p className="dev-hint" style={{ marginTop: 8 }}>
                      Visible skills: {publicPreview.skills.length > 0 ? publicPreview.skills.join(', ') : 'None / Hidden'} |
                      Languages: {publicPreview.languages.length > 0 ? publicPreview.languages.join(', ') : 'None / Hidden'}
                    </p>
                  </div>
                )}
              </div>
            )}

            <form className="dev-form" onSubmit={handleSave}>
              {/* Avatar + Read-Only Identity */}
              <div className="dev-top-grid">
                <div className="dev-avatar-card">
                  <div className="dev-avatar-circle">
                    {avatarUrl ? (
                      <img src={avatarUrl} alt={`${username} profile picture`} />
                    ) : (
                      <span>{username.slice(0, 1).toUpperCase()}</span>
                    )}
                  </div>
                  <div className="dev-avatar-actions">
                    {editingUsername ? (
                      <div className="dev-username-edit-row">
                        <input
                          type="text"
                          className="dev-input dev-username-input"
                          value={usernameDraft}
                          onChange={(e) => setUsernameDraft(e.target.value)}
                          maxLength={30}
                          aria-label="Edit developer username"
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
                            setUsernameDraft(editableUsername)
                            setEditingUsername(false)
                          }}
                          disabled={savingUsername}
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="dev-username-edit-row">
                        <div className="dev-avatar-name">{editableUsername || username}</div>
                        <button
                          type="button"
                          className="proj-tab-btn"
                          style={{ padding: '4px 10px', fontSize: '0.75rem' }}
                          onClick={() => {
                            setUsernameDraft(editableUsername || username)
                            setEditingUsername(true)
                            setErrorMsg('')
                            setSuccessMsg('')
                          }}
                        >
                          <Edit3 size={12} style={{ marginRight: 4, verticalAlign: '-1px' }} aria-hidden="true" />
                          Edit Username
                        </button>
                      </div>
                    )}
                    <div className="dev-hint">PNG, JPEG or WebP (max 2 MB, private storage)</div>
                    <div className="dev-avatar-btns">
                      <label className="dev-file-btn">
                        {uploadingAvatar ? (
                          <Loader2 size={14} className="spin-icon" aria-hidden="true" />
                        ) : (
                          <Camera size={14} aria-hidden="true" />
                        )}
                        <span>{uploadingAvatar ? 'Uploading...' : 'Upload Picture'}</span>
                        <input
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          onChange={handleAvatarChange}
                          disabled={uploadingAvatar}
                          hidden
                        />
                      </label>
                      {hasAvatar && (
                        <button
                          type="button"
                          className="dev-danger-btn"
                          onClick={handleAvatarRemove}
                          disabled={uploadingAvatar}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                          <span>Remove</span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                {/* Read-only statistics */}
                <div className="dev-readonly-stats">
                  <div className="dev-readonly-stat">
                    <span className="dev-readonly-stat__label">Completed Projects (Read-Only)</span>
                    <span className="dev-readonly-stat__val">{stats.completed_projects ?? 0}</span>
                  </div>
                  <div className="dev-readonly-stat">
                    <span className="dev-readonly-stat__label">Directory Status</span>
                    <button
                      type="button"
                      className={`dev-vis-pill ${isListed ? 'dev-vis-pill--on' : ''}`}
                      onClick={handleToggleListed}
                      aria-pressed={isListed}
                    >
                      {isListed ? <Eye size={13} aria-hidden="true" /> : <EyeOff size={13} aria-hidden="true" />}
                      <span>{isListed ? 'Listed in Find Developers' : 'Unlisted (Hidden)'}</span>
                    </button>
                  </div>
                </div>
              </div>

              {/* Headline, Specialization, Experience Level */}
              <div className="dev-two-col">
                <div className="dev-field">
                  <label htmlFor="dev-headline" className="dev-label">
                    Headline
                  </label>
                  <input
                    id="dev-headline"
                    type="text"
                    className="dev-input"
                    placeholder="e.g. Full-Stack Python & React Engineer"
                    value={headline}
                    onChange={(e) => setHeadline(e.target.value)}
                    maxLength={140}
                  />
                </div>

                <div className="dev-field">
                  <label htmlFor="dev-specialization" className="dev-label">
                    Specialization
                  </label>
                  <input
                    id="dev-specialization"
                    type="text"
                    className="dev-input"
                    placeholder="e.g. AI SaaS Backends & APIs"
                    value={specialization}
                    onChange={(e) => setSpecialization(e.target.value)}
                    maxLength={120}
                  />
                </div>
              </div>

              <div className="dev-two-col">
                <div className="dev-field">
                  <label htmlFor="dev-level" className="dev-label">
                    Experience Level
                  </label>
                  <select
                    id="dev-level"
                    className="dev-input"
                    value={experienceLevel}
                    onChange={(e) => setExperienceLevel(e.target.value)}
                  >
                    <option value="">Select experience level...</option>
                    {EXPERIENCE_LEVELS.map((lvl) => (
                      <option key={lvl} value={lvl}>
                        {lvl}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="dev-field">
                  <label htmlFor="dev-about" className="dev-label">
                    About / Introduction
                  </label>
                  <textarea
                    id="dev-about"
                    rows={3}
                    className="dev-input dev-textarea"
                    placeholder="Describe your background, engineering strengths, and how you work with clients..."
                    value={about}
                    onChange={(e) => setAbout(e.target.value)}
                    maxLength={2500}
                  />
                </div>
              </div>

              {/* Update 1 & 2: Editable Username + Current Company, City Name, Present Address */}
              <div className="dev-subpanel">
                <h3 className="dev-subpanel__title">
                  <Briefcase size={17} aria-hidden="true" />
                  <span>Identity &amp; Location Details</span>
                </h3>
                <div className="dev-three-col">
                  <div className="dev-field">
                    <label htmlFor="dev-username-input" className="dev-label">
                      Username *
                    </label>
                    <input
                      id="dev-username-input"
                      type="text"
                      className="dev-input"
                      value={editableUsername}
                      onChange={(e) => setEditableUsername(e.target.value)}
                      maxLength={30}
                      required
                    />
                  </div>
                  <div className="dev-field">
                    <label htmlFor="dev-current-company" className="dev-label">
                      Current Company
                    </label>
                    <input
                      id="dev-current-company"
                      type="text"
                      className="dev-input"
                      placeholder="e.g. ClarifyLabs Pvt Ltd or Freelance"
                      value={currentCompany}
                      onChange={(e) => setCurrentCompany(e.target.value)}
                      maxLength={140}
                    />
                  </div>
                  <div className="dev-field">
                    <label htmlFor="dev-city-name" className="dev-label">
                      City Name
                    </label>
                    <input
                      id="dev-city-name"
                      type="text"
                      className="dev-input"
                      placeholder="e.g. Hyderabad, Bengaluru..."
                      value={cityName}
                      onChange={(e) => setCityName(e.target.value)}
                      maxLength={100}
                    />
                  </div>
                </div>

                <div className="dev-field">
                  <label htmlFor="dev-present-address" className="dev-label">
                    Present Address
                  </label>
                  <textarea
                    id="dev-present-address"
                    rows={2}
                    className="dev-input dev-textarea"
                    placeholder="Street, area, city, state, postal code"
                    value={presentAddress}
                    onChange={(e) => setPresentAddress(e.target.value)}
                    maxLength={500}
                  />
                </div>
              </div>

              {/* Languages, Frameworks, Tools, Skills */}
              <div className="dev-two-col">
                <TagInputField
                  id="dev-languages-input"
                  label="Programming Languages"
                  placeholder="e.g. Python, JavaScript, TypeScript"
                  items={languages}
                  onChange={setLanguages}
                />
                <TagInputField
                  id="dev-frameworks-input"
                  label="Frameworks"
                  placeholder="e.g. React, Flask, FastAPI"
                  items={frameworks}
                  onChange={setFrameworks}
                />
              </div>

              <div className="dev-two-col">
                <TagInputField
                  id="dev-tools-input"
                  label="Tools"
                  placeholder="e.g. PostgreSQL, Docker, Supabase"
                  items={tools}
                  onChange={setTools}
                />
                <TagInputField
                  id="dev-skills-input"
                  label="Skills"
                  placeholder="e.g. Requirement Analysis, REST APIs"
                  items={skills}
                  onChange={setSkills}
                />
              </div>

              {/* Portfolio Links */}
              <div className="dev-subpanel">
                <h3 className="dev-subpanel__title">
                  <Globe size={17} aria-hidden="true" />
                  <span>Links (GitHub, LinkedIn, Portfolio)</span>
                </h3>
                <div className="dev-three-col">
                  <div className="dev-field">
                    <label htmlFor="dev-github" className="dev-label">
                      GitHub URL
                    </label>
                    <input
                      id="dev-github"
                      type="url"
                      className="dev-input"
                      placeholder="https://github.com/username"
                      value={portfolioLinks.github}
                      onChange={(e) =>
                        setPortfolioLinks((prev) => ({ ...prev, github: e.target.value }))
                      }
                    />
                  </div>
                  <div className="dev-field">
                    <label htmlFor="dev-linkedin" className="dev-label">
                      LinkedIn URL
                    </label>
                    <input
                      id="dev-linkedin"
                      type="url"
                      className="dev-input"
                      placeholder="https://linkedin.com/in/username"
                      value={portfolioLinks.linkedin}
                      onChange={(e) =>
                        setPortfolioLinks((prev) => ({ ...prev, linkedin: e.target.value }))
                      }
                    />
                  </div>
                  <div className="dev-field">
                    <label htmlFor="dev-portfolio" className="dev-label">
                      Portfolio Website
                    </label>
                    <input
                      id="dev-portfolio"
                      type="url"
                      className="dev-input"
                      placeholder="https://yourportfolio.dev"
                      value={portfolioLinks.portfolio}
                      onChange={(e) =>
                        setPortfolioLinks((prev) => ({ ...prev, portfolio: e.target.value }))
                      }
                    />
                  </div>
                </div>
              </div>

              {/* Previous Experience */}
              <div className="dev-subpanel">
                <div className="dev-subpanel__head">
                  <h3 className="dev-subpanel__title">
                    <Briefcase size={17} aria-hidden="true" />
                    <span>Previous Experience</span>
                  </h3>
                  <button type="button" className="dev-tag-add-btn" onClick={handleAddExperience}>
                    <Plus size={15} aria-hidden="true" />
                    <span>Add Project</span>
                  </button>
                </div>

                {experience.length === 0 ? (
                  <p className="dev-hint">No previous experience entries yet.</p>
                ) : (
                  <div className="dev-exp-list">
                    {experience.map((item, idx) => (
                      <div key={idx} className="dev-exp-card">
                        <div className="dev-exp-card__head">
                          <strong>Experience #{idx + 1}</strong>
                          <button
                            type="button"
                            className="dev-danger-btn"
                            onClick={() => handleRemoveExperience(idx)}
                          >
                            <Trash2 size={14} aria-hidden="true" />
                            <span>Remove</span>
                          </button>
                        </div>

                        <div className="dev-two-col">
                          <div className="dev-field">
                            <label htmlFor={`exp-name-${idx}`} className="dev-label">
                              Project Name *
                            </label>
                            <input
                              id={`exp-name-${idx}`}
                              type="text"
                              className="dev-input"
                              placeholder="e.g. FinTrack Portal"
                              value={item.project_name}
                              onChange={(e) =>
                                handleExpFieldChange(idx, 'project_name', e.target.value)
                              }
                              required
                            />
                          </div>
                          <div className="dev-field">
                            <label htmlFor={`exp-role-${idx}`} className="dev-label">
                              Role
                            </label>
                            <input
                              id={`exp-role-${idx}`}
                              type="text"
                              className="dev-input"
                              placeholder="e.g. Lead Backend Developer"
                              value={item.role}
                              onChange={(e) => handleExpFieldChange(idx, 'role', e.target.value)}
                            />
                          </div>
                        </div>

                        <div className="dev-two-col">
                          <div className="dev-field">
                            <label htmlFor={`exp-tech-${idx}`} className="dev-label">
                              Technologies (comma-separated)
                            </label>
                            <input
                              id={`exp-tech-${idx}`}
                              type="text"
                              className="dev-input"
                              placeholder="e.g. Python, Flask, React, Supabase"
                              value={item.technologiesInput}
                              onChange={(e) =>
                                handleExpFieldChange(idx, 'technologiesInput', e.target.value)
                              }
                            />
                          </div>
                          <div className="dev-field">
                            <label htmlFor={`exp-link-${idx}`} className="dev-label">
                              Optional Link
                            </label>
                            <div className="dev-input-link-wrap">
                              <input
                                id={`exp-link-${idx}`}
                                type="url"
                                className="dev-input"
                                placeholder="https://..."
                                value={item.link_url}
                                onChange={(e) =>
                                  handleExpFieldChange(idx, 'link_url', e.target.value)
                                }
                              />
                              {item.link_url && (
                                <a
                                  href={item.link_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="dev-ext-link"
                                  aria-label="Open experience link"
                                >
                                  <ExternalLink size={14} />
                                </a>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="dev-two-col">
                          <div className="dev-field">
                            <label htmlFor={`exp-desc-${idx}`} className="dev-label">
                              Description
                            </label>
                            <textarea
                              id={`exp-desc-${idx}`}
                              rows={2}
                              className="dev-input dev-textarea"
                              placeholder="What was built and your responsibilities..."
                              value={item.description}
                              onChange={(e) =>
                                handleExpFieldChange(idx, 'description', e.target.value)
                              }
                            />
                          </div>
                          <div className="dev-field">
                            <label htmlFor={`exp-outcome-${idx}`} className="dev-label">
                              Outcome
                            </label>
                            <textarea
                              id={`exp-outcome-${idx}`}
                              rows={2}
                              className="dev-input dev-textarea"
                              placeholder="Measurable impact or final result..."
                              value={item.outcome}
                              onChange={(e) =>
                                handleExpFieldChange(idx, 'outcome', e.target.value)
                              }
                            />
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Public Visibility Toggles */}
              <div className="dev-subpanel">
                <h3 className="dev-subpanel__title">
                  <Eye size={17} aria-hidden="true" />
                  <span>Field Public Visibility (Private items are never exposed or searchable)</span>
                </h3>
                <div className="dev-vis-grid">
                  {VISIBILITY_FIELDS.map((item) => {
                    const enabled = Boolean(visibility[item.key])
                    return (
                      <button
                        key={item.key}
                        type="button"
                        className={`dev-vis-toggle ${enabled ? 'dev-vis-toggle--on' : ''}`}
                        onClick={() => handleToggleVisibility(item.key)}
                        aria-pressed={enabled}
                      >
                        <span>{item.label}</span>
                        <span className="dev-vis-state">{enabled ? 'Public' : 'Private'}</span>
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="dev-save-row">
                <motion.button
                  type="submit"
                  className="btn-bubble btn-bubble--navy"
                  disabled={saving}
                  whileHover={shouldReduceMotion || saving ? undefined : { scale: 1.02, y: -1 }}
                  whileTap={shouldReduceMotion || saving ? undefined : { scale: 0.96, y: 1 }}
                >
                  {saving ? (
                    <>
                      <Loader2 size={17} className="spin-icon" aria-hidden="true" />
                      <span>Saving Profile...</span>
                    </>
                  ) : (
                    <>
                      <Save size={17} aria-hidden="true" />
                      <span>Save Developer Profile</span>
                    </>
                  )}
                  <SparkleEffect bursts={bursts} />
                </motion.button>
              </div>
            </form>
          </>
        )}
      </div>
    </motion.section>
  )
}

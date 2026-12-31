import { useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  AlertTriangle,
  Bell,
  CheckCircle2,
  Eye,
  Loader2,
  Lock,
  Mail,
  Save,
  ShieldCheck,
  ShieldPlus,
} from 'lucide-react'
import { authApi } from '../../services/api'
import '../../pages/AuthPages.css'
import './AccountSettingsPanels.css'

const DEV_PORTFOLIO_FIELD_LABELS = [
  { key: 'avatar', label: 'Profile Picture' },
  { key: 'headline', label: 'Headline' },
  { key: 'about', label: 'About / Bio' },
  { key: 'experience_level', label: 'Experience Level' },
  { key: 'specialization', label: 'Specialization' },
  { key: 'languages', label: 'Languages' },
  { key: 'frameworks', label: 'Frameworks' },
  { key: 'tools', label: 'Tools' },
  { key: 'skills', label: 'Skills' },
  { key: 'experience', label: 'Previous Experience' },
  { key: 'github', label: 'GitHub Link' },
  { key: 'linkedin', label: 'LinkedIn Link' },
  { key: 'portfolio', label: 'Portfolio Link' },
  { key: 'stats', label: 'Completed Stats' },
]

function BubbleToggle({ id, checked, onChange, label }) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={Boolean(checked)}
      aria-label={label}
      className={`acct-toggle-btn ${checked ? 'acct-toggle-btn--on' : ''}`}
      onClick={() => onChange(!checked)}
    >
      <span className="acct-toggle-thumb" />
    </button>
  )
}

export function AccountPreferencesPanel({ accessToken, role }) {
  const shouldReduceMotion = useReducedMotion()
  const isDeveloper = role === 'developer'
  const roleLabel = isDeveloper ? 'DEVELOPER' : 'CLIENT'

  const [loading, setLoading] = useState(true)
  const [schemaReady, setSchemaReady] = useState(true)
  const [schemaNotice, setSchemaNotice] = useState('')

  const [categoriesMeta, setCategoriesMeta] = useState([])
  const [mandatoryMeta, setMandatoryMeta] = useState([])
  const [notifications, setNotifications] = useState({
    channels: { in_app: true, email: true },
    categories: {},
  })
  const [privacy, setPrivacy] = useState({})

  const [savingNotifs, setSavingNotifs] = useState(false)
  const [notifError, setNotifError] = useState('')
  const [notifSuccess, setNotifSuccess] = useState('')

  const [savingPrivacy, setSavingPrivacy] = useState(false)
  const [privacyError, setPrivacyError] = useState('')
  const [privacySuccess, setPrivacySuccess] = useState('')

  useEffect(() => {
    if (!accessToken) return undefined
    let cancelled = false
    authApi
      .getAccountPreferences(accessToken)
      .then((res) => {
        if (cancelled) return
        setSchemaReady(res.schema_ready !== false)
        setSchemaNotice(res.message || '')
        setCategoriesMeta(res.category_metadata || [])
        setMandatoryMeta(res.mandatory_security_metadata || [])
        if (res.notifications) setNotifications(res.notifications)
        if (res.privacy) setPrivacy(res.privacy)
        setLoading(false)
      })
      .catch((err) => {
        if (cancelled) return
        setNotifError(err?.message || 'Unable to load preferences right now.')
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [accessToken])

  const handleToggleChannel = (channelKey, nextVal) => {
    setNotifSuccess('')
    setNotifError('')
    setNotifications((prev) => ({
      ...prev,
      channels: {
        ...prev.channels,
        [channelKey]: nextVal,
      },
    }))
  }

  const handleToggleCategory = (catKey, field, nextVal) => {
    setNotifSuccess('')
    setNotifError('')
    setNotifications((prev) => {
      const current = prev.categories?.[catKey] || { enabled: true, in_app: true, email: true }
      return {
        ...prev,
        categories: {
          ...prev.categories,
          [catKey]: {
            ...current,
            [field]: nextVal,
          },
        },
      }
    })
  }

  const handleSaveNotifications = async () => {
    if (savingNotifs) return
    setNotifError('')
    setNotifSuccess('')
    setSavingNotifs(true)
    try {
      const res = await authApi.saveNotificationPreferences(accessToken, {
        channels: notifications.channels,
        categories: notifications.categories,
      })
      if (res.notifications) setNotifications(res.notifications)
      setNotifSuccess(res.message || 'Notification preferences saved.')
    } catch (err) {
      setNotifError(err?.message || 'Could not save notification preferences.')
    } finally {
      setSavingNotifs(false)
    }
  }

  const handleTogglePrivacyField = (key, nextVal) => {
    setPrivacySuccess('')
    setPrivacyError('')
    setPrivacy((prev) => {
      const next = { ...prev, [key]: nextVal }
      if (isDeveloper && key === 'portfolio_visibility' && prev.developer_fields) {
        next.developer_fields = {
          ...prev.developer_fields,
          experience: nextVal,
          github: nextVal,
          linkedin: nextVal,
          portfolio: nextVal,
        }
      }
      return next
    })
  }

  const handleToggleDevField = (fieldKey) => {
    if (!isDeveloper) return
    setPrivacySuccess('')
    setPrivacyError('')
    setPrivacy((prev) => {
      const curFields = prev.developer_fields || {}
      const updatedFields = { ...curFields, [fieldKey]: !curFields[fieldKey] }
      const anyPortfolioOn = ['experience', 'github', 'linkedin', 'portfolio'].some(
        (k) => updatedFields[k] !== false,
      )
      return {
        ...prev,
        developer_fields: updatedFields,
        portfolio_visibility: anyPortfolioOn,
      }
    })
  }

  const handleSavePrivacy = async () => {
    if (savingPrivacy) return
    setPrivacyError('')
    setPrivacySuccess('')
    setSavingPrivacy(true)
    try {
      const res = await authApi.savePrivacyPreferences(accessToken, privacy)
      if (res.privacy) setPrivacy(res.privacy)
      setPrivacySuccess(res.message || 'Privacy preferences saved.')
    } catch (err) {
      setPrivacyError(err?.message || 'Could not save privacy preferences.')
    } finally {
      setSavingPrivacy(false)
    }
  }

  if (loading) {
    return (
      <div className="dash-loading-card" role="status">
        <Loader2 size={20} className="spin-icon" aria-hidden="true" />
        <span>Loading Notification &amp; Privacy Preferences...</span>
      </div>
    )
  }

  return (
    <>
      {/* FEATURE 3: NOTIFICATION PREFERENCES */}
      <motion.section
        className="dash-panel acct-settings-card"
        initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
        animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
        transition={{ duration: 0.36 }}
        aria-labelledby="notif-prefs-heading"
      >
        <div className="dash-panel__head" style={{ marginBottom: 0 }}>
          <div className="dash-panel__title-group">
            <span className="dash-panel__icon" aria-hidden="true">
              <Bell size={20} />
            </span>
            <div>
              <h2 id="notif-prefs-heading" className="dash-panel__title">
                Notification Preferences
              </h2>
              <p className="dash-panel__subtitle">
                Configure delivery channels and category controls for your {roleLabel.toLowerCase()} account. Critical security alerts remain locked ON.
              </p>
            </div>
          </div>
          <span className="dash-role-pill">{roleLabel} ALERTS</span>
        </div>

        {!schemaReady && (
          <div className="auth-alert auth-alert--info" role="status">
            <AlertTriangle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>
              {schemaNotice ||
                'Run backend/phase8_account_settings_migration.sql in Supabase SQL Editor to persist preferences.'}
            </span>
          </div>
        )}

        {notifSuccess && (
          <div className="auth-alert auth-alert--success" role="status">
            <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{notifSuccess}</span>
          </div>
        )}

        {notifError && (
          <div className="auth-alert auth-alert--error" role="alert">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{notifError}</span>
          </div>
        )}

        {/* Global Channels */}
        <div className="acct-channels-bar">
          <div className="acct-switch-tile">
            <div className="acct-switch-tile__text">
              <div className="acct-switch-tile__title">In-App Notifications</div>
              <div className="acct-switch-tile__sub">
                Show real-time alerts in the ClarifyAI dashboard notification bell.
              </div>
            </div>
            <BubbleToggle
              id="channel-in-app-switch"
              checked={notifications.channels?.in_app !== false}
              onChange={(val) => handleToggleChannel('in_app', val)}
              label="Toggle in-app notifications"
            />
          </div>

          <div className="acct-switch-tile">
            <div className="acct-switch-tile__text">
              <div className="acct-switch-tile__title">Email Notifications</div>
              <div className="acct-switch-tile__sub">
                Deliver optional alerts to your registered primary email via Gmail SMTP.
              </div>
            </div>
            <BubbleToggle
              id="channel-email-switch"
              checked={notifications.channels?.email !== false}
              onChange={(val) => handleToggleChannel('email', val)}
              label="Toggle email notifications"
            />
          </div>
        </div>

        {/* 6 Configurable Categories */}
        <div className="acct-pref-list" role="list" aria-label="Notification categories">
          {categoriesMeta.map((cat) => {
            const cfg = notifications.categories?.[cat.key] || {
              enabled: true,
              in_app: true,
              email: true,
            }
            const catOn = cfg.enabled !== false
            const inAppOn = cfg.in_app !== false && notifications.channels?.in_app !== false
            const emailOn = cfg.email !== false && notifications.channels?.email !== false

            return (
              <div key={cat.key} className="acct-pref-row" role="listitem">
                <div className="acct-pref-row__info">
                  <div className="acct-pref-row__title">{cat.label}</div>
                  <div className="acct-pref-row__desc">{cat.description}</div>
                </div>
                <div className="acct-pref-row__controls">
                  <button
                    type="button"
                    className={`acct-channel-pill ${inAppOn && catOn ? 'acct-channel-pill--active' : ''}`}
                    onClick={() => handleToggleCategory(cat.key, 'in_app', cfg.in_app === false)}
                    disabled={!catOn || notifications.channels?.in_app === false}
                    aria-pressed={Boolean(cfg.in_app !== false)}
                  >
                    <Bell size={13} aria-hidden="true" />
                    <span>In-App: {cfg.in_app !== false ? 'ON' : 'OFF'}</span>
                  </button>
                  <button
                    type="button"
                    className={`acct-channel-pill ${emailOn && catOn ? 'acct-channel-pill--active' : ''}`}
                    onClick={() => handleToggleCategory(cat.key, 'email', cfg.email === false)}
                    disabled={!catOn || notifications.channels?.email === false}
                    aria-pressed={Boolean(cfg.email !== false)}
                  >
                    <Mail size={13} aria-hidden="true" />
                    <span>Email: {cfg.email !== false ? 'ON' : 'OFF'}</span>
                  </button>
                  <BubbleToggle
                    id={`notif-cat-${cat.key}`}
                    checked={catOn}
                    onChange={(val) => handleToggleCategory(cat.key, 'enabled', val)}
                    label={`Toggle ${cat.label}`}
                  />
                </div>
              </div>
            )
          })}
        </div>

        {/* Mandatory Security Notifications (Always Locked On) */}
        <div className="acct-mandatory-box" aria-labelledby="mandatory-sec-heading">
          <div className="acct-subcard__head">
            <div>
              <h3 id="mandatory-sec-heading" className="acct-subcard__title">
                <Lock size={15} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} aria-hidden="true" />
                Mandatory Security Notifications (Always Active)
              </h3>
              <p className="acct-subcard__desc">
                These security-critical notifications protect your account and cannot be turned off.
              </p>
            </div>
            <span className="acct-mandatory-badge">
              <ShieldCheck size={13} aria-hidden="true" />
              <span>Always On — Locked</span>
            </span>
          </div>

          <div className="acct-mandatory-grid">
            {mandatoryMeta.map((item) => (
              <div key={item.key} className="acct-mandatory-item">
                <div>
                  <div className="acct-pref-row__title" style={{ fontSize: '0.86rem' }}>
                    {item.label}
                  </div>
                  <div className="acct-pref-row__desc" style={{ fontSize: '0.77rem' }}>
                    {item.description}
                  </div>
                </div>
                <span className="acct-mandatory-badge">Required</span>
              </div>
            ))}
          </div>
        </div>

        <div className="acct-actions-row">
          <button
            type="button"
            className="btn-bubble btn-bubble--navy"
            onClick={handleSaveNotifications}
            disabled={savingNotifs || !schemaReady}
          >
            {savingNotifs ? (
              <>
                <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                <span>Saving Preferences...</span>
              </>
            ) : (
              <>
                <Save size={16} aria-hidden="true" />
                <span>Save Notification Preferences</span>
              </>
            )}
          </button>
        </div>
      </motion.section>

      {/* FEATURE 4: PRIVACY PREFERENCES (Role-Specific) */}
      <motion.section
        className="dash-panel acct-settings-card"
        initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
        animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
        transition={{ duration: 0.38 }}
        aria-labelledby="privacy-prefs-heading"
      >
        <div className="dash-panel__head" style={{ marginBottom: 0 }}>
          <div className="dash-panel__title-group">
            <span className="dash-panel__icon" aria-hidden="true">
              <Eye size={20} />
            </span>
            <div>
              <h2 id="privacy-prefs-heading" className="dash-panel__title">
                Privacy Preferences
              </h2>
              <p className="dash-panel__subtitle">
                {isDeveloper
                  ? 'Control how clients discover your Developer profile in Find Developers and which portfolio sections are visible.'
                  : 'Control how your workspace identity and optional communication previews are shared inside active projects.'}
              </p>
            </div>
          </div>
          <span className="dash-role-pill">{roleLabel} PRIVACY</span>
        </div>

        {privacySuccess && (
          <div className="auth-alert auth-alert--success" role="status">
            <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{privacySuccess}</span>
          </div>
        )}

        {privacyError && (
          <div className="auth-alert auth-alert--error" role="alert">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{privacyError}</span>
          </div>
        )}

        <div className="acct-privacy-note">
          <ShieldPlus size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>
            <strong>Private Account Identity Protection:</strong> Your registered primary email, backup recovery email, password state, and OTP records are strictly private and never exposed publicly or in Find Developers.
          </span>
        </div>

        <div className="acct-pref-list">
          <div className="acct-pref-row">
            <div className="acct-pref-row__info">
              <div className="acct-pref-row__title">Public Profile Visibility</div>
              <div className="acct-pref-row__desc">
                {isDeveloper
                  ? 'Allow ClarifyAI clients to view your public professional developer profile summary.'
                  : 'Allow assigned developers to view your workspace profile name and role context (clients are never listed in Find Developers).'}
              </div>
            </div>
            <BubbleToggle
              id="privacy-public-profile"
              checked={privacy.public_profile_visibility !== false}
              onChange={(val) => handleTogglePrivacyField('public_profile_visibility', val)}
              label="Toggle public profile visibility"
            />
          </div>

          {isDeveloper ? (
            <>
              <div className="acct-pref-row">
                <div className="acct-pref-row__info">
                  <div className="acct-pref-row__title">Discoverable in Find Developers</div>
                  <div className="acct-pref-row__desc">
                    Synchronized with My Developer Profile. Turn OFF to hide your card from client directory searches.
                  </div>
                </div>
                <BubbleToggle
                  id="privacy-dev-discoverable"
                  checked={privacy.discoverable_in_directory !== false}
                  onChange={(val) => handleTogglePrivacyField('discoverable_in_directory', val)}
                  label="Toggle Find Developers discoverability"
                />
              </div>

              <div className="acct-pref-row">
                <div className="acct-pref-row__info">
                  <div className="acct-pref-row__title">
                    Portfolio &amp; Professional Profile Visibility
                  </div>
                  <div className="acct-pref-row__desc">
                    Master switch for GitHub, LinkedIn, Portfolio URL, and Previous Experience visibility.
                  </div>
                </div>
                <BubbleToggle
                  id="privacy-dev-portfolio"
                  checked={privacy.portfolio_visibility !== false}
                  onChange={(val) => handleTogglePrivacyField('portfolio_visibility', val)}
                  label="Toggle portfolio and professional profile visibility"
                />
              </div>

              <div className="acct-subcard">
                <div className="acct-subcard__head">
                  <div>
                    <h3 className="acct-subcard__title">Granular Developer Field Visibility</h3>
                    <p className="acct-subcard__desc">
                      Choose exactly which public fields appear in Find Developers and public previews.
                    </p>
                  </div>
                </div>
                <div className="acct-dev-field-grid">
                  {DEV_PORTFOLIO_FIELD_LABELS.map((item) => {
                    const isOn = privacy.developer_fields?.[item.key] !== false
                    return (
                      <button
                        key={item.key}
                        type="button"
                        className={`acct-field-chip ${isOn ? 'acct-field-chip--on' : ''}`}
                        onClick={() => handleToggleDevField(item.key)}
                        aria-pressed={isOn}
                      >
                        <span>{item.label}</span>
                        <span>{isOn ? 'Public' : 'Private'}</span>
                      </button>
                    )
                  })}
                </div>
              </div>

              <div className="acct-pref-row">
                <div className="acct-pref-row__info">
                  <div className="acct-pref-row__title">Accept New Project Invitations</div>
                  <div className="acct-pref-row__desc">
                    Allow clients who discover your profile to send new project invitations.
                  </div>
                </div>
                <BubbleToggle
                  id="privacy-dev-invitations"
                  checked={privacy.allow_project_invitations !== false}
                  onChange={(val) => handleTogglePrivacyField('allow_project_invitations', val)}
                  label="Toggle accepting project invitations"
                />
              </div>
            </>
          ) : (
            <>
              <div className="acct-pref-row">
                <div className="acct-pref-row__info">
                  <div className="acct-pref-row__title">
                    Workspace Profile Context Visibility
                  </div>
                  <div className="acct-pref-row__desc">
                    Allow invited and assigned developers to see non-sensitive project owner details inside shared project workspaces.
                  </div>
                </div>
                <BubbleToggle
                  id="privacy-client-workspace-profile"
                  checked={privacy.show_profile_to_invited_developers !== false}
                  onChange={(val) =>
                    handleTogglePrivacyField('show_profile_to_invited_developers', val)
                  }
                  label="Toggle workspace profile visibility to invited developers"
                />
              </div>

              <div className="acct-pref-row">
                <div className="acct-pref-row__info">
                  <div className="acct-pref-row__title">
                    Optional Developer Clarification Follow-Ups
                  </div>
                  <div className="acct-pref-row__desc">
                    Allow optional clarification follow-up reminders while active projects are underway.
                  </div>
                </div>
                <BubbleToggle
                  id="privacy-client-followups"
                  checked={privacy.allow_developer_followup_messages !== false}
                  onChange={(val) =>
                    handleTogglePrivacyField('allow_developer_followup_messages', val)
                  }
                  label="Toggle developer clarification follow-up preference"
                />
              </div>
            </>
          )}

          <div className="acct-pref-row">
            <div className="acct-pref-row__info">
              <div className="acct-pref-row__title">Include Message Previews in Email Alerts</div>
              <div className="acct-pref-row__desc">
                When disabled, workspace email alerts omit chat or clarification body text and prompt you to sign in instead.
              </div>
            </div>
            <BubbleToggle
              id="privacy-email-previews"
              checked={privacy.include_details_in_email_alerts !== false}
              onChange={(val) => handleTogglePrivacyField('include_details_in_email_alerts', val)}
              label="Toggle email preview details"
            />
          </div>
        </div>

        <div className="acct-actions-row">
          <button
            type="button"
            className="btn-bubble btn-bubble--navy"
            onClick={handleSavePrivacy}
            disabled={savingPrivacy || !schemaReady}
          >
            {savingPrivacy ? (
              <>
                <Loader2 size={16} className="spin-icon" aria-hidden="true" />
                <span>Saving Privacy...</span>
              </>
            ) : (
              <>
                <Save size={16} aria-hidden="true" />
                <span>Save Privacy Preferences</span>
              </>
            )}
          </button>
        </div>
      </motion.section>
    </>
  )
}

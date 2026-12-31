import { useCallback, useEffect, useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertCircle,
  Briefcase,
  CheckCircle2,
  ExternalLink,
  Filter,
  FolderCheck,
  Globe,
  Info,
  Loader2,
  Search,
  Send,
  UserCheck,
  Users,
  X,
} from 'lucide-react'
import { authApi } from '../../services/api'
import './DeveloperPanels.css'

export function FindDevelopersPanel({ accessToken, onInvited, onOpenNewProject }) {
  const shouldReduceMotion = useReducedMotion()

  const [developers, setDevelopers] = useState([])
  const [filtersMeta, setFiltersMeta] = useState({
    languages: [],
    frameworks: [],
    skills: [],
    experience_levels: ['Junior', 'Mid-Level', 'Senior', 'Lead', 'Principal'],
  })
  const [query, setQuery] = useState('')
  const [skillFilter, setSkillFilter] = useState('')
  const [languageFilter, setLanguageFilter] = useState('')
  const [frameworkFilter, setFrameworkFilter] = useState('')
  const [levelFilter, setLevelFilter] = useState('')

  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [inviteTarget, setInviteTarget] = useState('')
  const [inviteProjects, setInviteProjects] = useState([])
  const [loadingInviteProjects, setLoadingInviteProjects] = useState(false)
  const [selectedProjectId, setSelectedProjectId] = useState('')
  const [inviteMessage, setInviteMessage] = useState('')
  const [sendingInvite, setSendingInvite] = useState(false)
  const [inviteError, setInviteError] = useState('')

  const [selectedDev, setSelectedDev] = useState(null)
  const [loadingDetail, setLoadingDetail] = useState(false)

  const loadDirectory = useCallback(
    (params = {}) => {
      setLoading(true)
      setErrorMsg('')
      authApi
        .findDevelopers(accessToken, params)
        .then((res) => {
          setDevelopers(res.developers || [])
          if (res.filters) {
            setFiltersMeta(res.filters)
          }
          setLoading(false)
        })
        .catch((err) => {
          setErrorMsg(err?.message || 'Unable to load developer directory.')
          setLoading(false)
        })
    },
    [accessToken],
  )

  useEffect(() => {
    const timer = window.setTimeout(() => {
      loadDirectory({
        q: query,
        skill: skillFilter,
        language: languageFilter,
        framework: frameworkFilter,
        experience_level: levelFilter,
      })
    }, 180)
    return () => window.clearTimeout(timer)
  }, [query, skillFilter, languageFilter, frameworkFilter, levelFilter, loadDirectory])

  const handleOpenProfile = async (username) => {
    setLoadingDetail(true)
    setErrorMsg('')
    try {
      const res = await authApi.getPublicDeveloper(accessToken, username)
      setSelectedDev(res.developer)
    } catch (err) {
      setErrorMsg(err?.message || 'Unable to open developer profile.')
    } finally {
      setLoadingDetail(false)
    }
  }

  const [inviteSuccess, setInviteSuccess] = useState('')

  const handleOpenInviteModal = async (username) => {
    setInviteTarget(username)
    setInviteMessage('')
    setInviteError('')
    setInviteProjects([])
    setSelectedProjectId('')
    setLoadingInviteProjects(true)
    try {
      const res = await authApi.listProjects(accessToken, { status: 'ACTIVE' })
      const available = (res.projects || []).filter((p) => !p.assigned_developer)
      setInviteProjects(available)
      if (available.length > 0) {
        setSelectedProjectId(available[0].id)
      }
    } catch (err) {
      setInviteError(err?.message || 'Unable to load your ACTIVE projects.')
    } finally {
      setLoadingInviteProjects(false)
    }
  }

  const handleSendInvite = async (e) => {
    e.preventDefault()
    if (!inviteTarget || !selectedProjectId || sendingInvite) return
    setSendingInvite(true)
    setInviteError('')
    setInviteSuccess('')
    try {
      const res = await authApi.inviteDeveloper(accessToken, selectedProjectId, {
        developer_username: inviteTarget,
        invitation_message: inviteMessage,
      })
      const successText = res.warning
        ? `${res.message} (${res.warning})`
        : res.message || `Invitation sent to ${inviteTarget}.`
      setInviteSuccess(successText)
      setInviteTarget('')
      setInviteMessage('')
      onInvited?.()
    } catch (err) {
      setInviteError(err?.message || 'Unable to send invitation.')
    } finally {
      setSendingInvite(false)
    }
  }

  const clearFilters = () => {
    setQuery('')
    setSkillFilter('')
    setLanguageFilter('')
    setFrameworkFilter('')
    setLevelFilter('')
  }

  const hasFilters = Boolean(query || skillFilter || languageFilter || frameworkFilter || levelFilter)

  return (
    <motion.section
      className="dev-dir-wrap"
      initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
      animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      aria-labelledby="find-devs-heading"
    >
      <div className="dash-panel">
        <div className="dash-panel__head">
          <div>
            <h2 id="find-devs-heading" className="dash-panel__title">
              Find Developers
            </h2>
            <p className="dash-panel__subtitle">
              Discover ClarifyAI developers using approved public skills, languages, frameworks, and experience. Private contact details are never exposed.
            </p>
          </div>
          <span className="dash-role-pill">{developers.length} Available</span>
        </div>

        {/* Search and filters */}
        <div className="dev-filter-bar">
          <div className="dev-search-wrap">
            <Search size={17} className="dev-search-icon" aria-hidden="true" />
            <input
              type="search"
              className="dev-input dev-search-input"
              placeholder="Search by username, skills, languages, frameworks, or specialization..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              aria-label="Search developers"
            />
          </div>

          <div className="dev-filter-selects">
            <div className="dev-filter-label">
              <Filter size={14} aria-hidden="true" />
              <span>Filters:</span>
            </div>

            <select
              className="dev-input dev-select-sm"
              value={levelFilter}
              onChange={(e) => setLevelFilter(e.target.value)}
              aria-label="Filter by experience level"
            >
              <option value="">All Levels</option>
              {(filtersMeta.experience_levels || []).map((lvl) => (
                <option key={lvl} value={lvl}>
                  {lvl}
                </option>
              ))}
            </select>

            <select
              className="dev-input dev-select-sm"
              value={languageFilter}
              onChange={(e) => setLanguageFilter(e.target.value)}
              aria-label="Filter by programming language"
            >
              <option value="">All Languages</option>
              {(filtersMeta.languages || []).map((lang) => (
                <option key={lang} value={lang}>
                  {lang}
                </option>
              ))}
            </select>

            <select
              className="dev-input dev-select-sm"
              value={frameworkFilter}
              onChange={(e) => setFrameworkFilter(e.target.value)}
              aria-label="Filter by framework"
            >
              <option value="">All Frameworks</option>
              {(filtersMeta.frameworks || []).map((fw) => (
                <option key={fw} value={fw}>
                  {fw}
                </option>
              ))}
            </select>

            <select
              className="dev-input dev-select-sm"
              value={skillFilter}
              onChange={(e) => setSkillFilter(e.target.value)}
              aria-label="Filter by skill"
            >
              <option value="">All Skills</option>
              {(filtersMeta.skills || []).map((sk) => (
                <option key={sk} value={sk}>
                  {sk}
                </option>
              ))}
            </select>

            {hasFilters && (
              <button type="button" className="dev-tag-add-btn" onClick={clearFilters}>
                Clear
              </button>
            )}
          </div>
        </div>

        {errorMsg && (
          <div className="auth-alert auth-alert--error clarify-retry-row" role="alert" style={{ marginBottom: 16 }}>
            <div className="clarify-retry-row__msg">
              <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
            <button
              type="button"
              className="btn-bubble btn-bubble--outline dev-card-btn"
              onClick={() =>
                loadDirectory({
                  q: query,
                  skill: skillFilter,
                  language: languageFilter,
                  framework: frameworkFilter,
                  experience_level: levelFilter,
                })
              }
              disabled={loading}
            >
              Retry
            </button>
          </div>
        )}

        {inviteSuccess && (
          <div className="auth-alert auth-alert--success" role="status" style={{ marginBottom: 16 }}>
            <CheckCircle2 size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{inviteSuccess}</span>
          </div>
        )}

        {loading ? (
          <div className="clarify-skeleton-list" role="status" aria-live="polite" aria-label="Searching public developer profiles">
            <div className="clarify-skeleton-row" />
            <div className="clarify-skeleton-row" />
          </div>
        ) : developers.length === 0 ? (
          <div className="dash-empty-box">
            <Users size={26} aria-hidden="true" />
            <strong>{hasFilters ? 'No developers match these filters' : 'No public developer profiles yet'}</strong>
            <p>
              {hasFilters
                ? 'Try clearing or broadening your search filters.'
                : 'When developers publish their profiles, they will appear here.'}
            </p>
          </div>
        ) : (
          <div className="dev-cards-grid">
            {developers.map((dev) => (
              <motion.article
                key={dev.username}
                className="dev-dir-card"
                whileHover={shouldReduceMotion ? undefined : { y: -4 }}
                transition={{ duration: 0.22 }}
              >
                <div className="dev-dir-card__top">
                  <div className="dev-avatar-circle dev-avatar-circle--sm">
                    {dev.avatar_url ? (
                      <img src={dev.avatar_url} alt={`${dev.username} avatar`} />
                    ) : (
                      <span>{dev.username.slice(0, 1).toUpperCase()}</span>
                    )}
                  </div>
                  <div className="dev-dir-card__identity">
                    <h3 className="dev-dir-card__name">{dev.username}</h3>
                    {dev.experience_level && (
                      <span className="dev-level-pill">{dev.experience_level}</span>
                    )}
                  </div>
                </div>

                <p className="dev-dir-card__intro">
                  {dev.headline || dev.about || 'ClarifyAI Developer'}
                </p>

                {dev.skills?.length > 0 && (
                  <div className="dev-mini-group">
                    <span className="dev-mini-label">Main Skills</span>
                    <div className="dev-chip-list">
                      {dev.skills.slice(0, 4).map((skill) => (
                        <span key={skill} className="dev-chip dev-chip--static">
                          {skill}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {dev.languages?.length > 0 && (
                  <div className="dev-mini-group">
                    <span className="dev-mini-label">Languages</span>
                    <div className="dev-chip-list">
                      {dev.languages.slice(0, 4).map((lang) => (
                        <span key={lang} className="dev-chip dev-chip--blue">
                          {lang}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {dev.frameworks?.length > 0 && (
                  <div className="dev-mini-group">
                    <span className="dev-mini-label">Frameworks</span>
                    <div className="dev-chip-list">
                      {dev.frameworks.slice(0, 4).map((fw) => (
                        <span key={fw} className="dev-chip dev-chip--orange">
                          {fw}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {dev.stats && (
                  <div className="dev-dir-card__stat">
                    <FolderCheck size={14} aria-hidden="true" />
                    <span>{dev.completed_projects ?? 0} Completed Projects</span>
                  </div>
                )}

                <div className="dev-dir-card__actions">
                  <button
                    type="button"
                    className="btn-bubble btn-bubble--outline dev-card-btn"
                    onClick={() => handleOpenProfile(dev.username)}
                    disabled={loadingDetail}
                  >
                    <UserCheck size={15} aria-hidden="true" />
                    <span>View Full Profile</span>
                  </button>
                  <button
                    type="button"
                    className="btn-bubble btn-bubble--navy dev-card-btn"
                    onClick={() => handleOpenInviteModal(dev.username)}
                  >
                    <Send size={14} aria-hidden="true" />
                    <span>Invite to Project</span>
                  </button>
                </div>
              </motion.article>
            ))}
          </div>
        )}
      </div>

      {/* Full Public Profile Modal */}
      {selectedDev && (
        <div
          className="dev-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="full-dev-modal-title"
          onClick={() => setSelectedDev(null)}
        >
          <div className="dev-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="dev-modal-head">
              <div className="dev-dir-card__top">
                <div className="dev-avatar-circle">
                  {selectedDev.avatar_url ? (
                    <img src={selectedDev.avatar_url} alt={`${selectedDev.username} avatar`} />
                  ) : (
                    <span>{selectedDev.username.slice(0, 1).toUpperCase()}</span>
                  )}
                </div>
                <div>
                  <h3 id="full-dev-modal-title" className="dev-modal-title">
                    {selectedDev.username}
                  </h3>
                  {selectedDev.headline && (
                    <p className="dev-modal-headline">{selectedDev.headline}</p>
                  )}
                  <div className="dev-modal-badges">
                    {selectedDev.experience_level && (
                      <span className="dev-level-pill">{selectedDev.experience_level}</span>
                    )}
                    {selectedDev.specialization && (
                      <span className="dev-chip dev-chip--orange">{selectedDev.specialization}</span>
                    )}
                  </div>
                </div>
              </div>

              <button
                type="button"
                className="dash-icon-btn"
                onClick={() => setSelectedDev(null)}
                aria-label="Close developer profile"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>

            <div className="dev-modal-body">
              {selectedDev.about && (
                <div className="dev-modal-section">
                  <h4>About</h4>
                  <p>{selectedDev.about}</p>
                </div>
              )}

              <div className="dev-modal-tags-grid">
                {selectedDev.skills?.length > 0 && (
                  <div className="dev-modal-section">
                    <h4>Skills</h4>
                    <div className="dev-chip-list">
                      {selectedDev.skills.map((s) => (
                        <span key={s} className="dev-chip dev-chip--static">
                          {s}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {selectedDev.languages?.length > 0 && (
                  <div className="dev-modal-section">
                    <h4>Languages</h4>
                    <div className="dev-chip-list">
                      {selectedDev.languages.map((l) => (
                        <span key={l} className="dev-chip dev-chip--blue">
                          {l}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {selectedDev.frameworks?.length > 0 && (
                  <div className="dev-modal-section">
                    <h4>Frameworks</h4>
                    <div className="dev-chip-list">
                      {selectedDev.frameworks.map((f) => (
                        <span key={f} className="dev-chip dev-chip--orange">
                          {f}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {selectedDev.tools?.length > 0 && (
                  <div className="dev-modal-section">
                    <h4>Tools</h4>
                    <div className="dev-chip-list">
                      {selectedDev.tools.map((t) => (
                        <span key={t} className="dev-chip dev-chip--static">
                          {t}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {selectedDev.experience?.length > 0 && (
                <div className="dev-modal-section">
                  <h4>
                    <Briefcase size={15} style={{ display: 'inline', marginRight: 6, verticalAlign: '-2px' }} aria-hidden="true" />
                    Previous Experience
                  </h4>
                  <div className="dev-exp-list">
                    {selectedDev.experience.map((exp, idx) => (
                      <div key={exp.id || idx} className="dev-exp-card">
                        <div className="dev-exp-card__head">
                          <strong>{exp.project_name}</strong>
                          {exp.role && <span className="dev-level-pill">{exp.role}</span>}
                        </div>
                        {exp.description && <p className="dev-modal-p">{exp.description}</p>}
                        {exp.outcome && (
                          <p className="dev-modal-outcome">
                            <CheckCircle2 size={14} aria-hidden="true" />
                            <span>{exp.outcome}</span>
                          </p>
                        )}
                        {exp.technologies?.length > 0 && (
                          <div className="dev-chip-list" style={{ marginTop: 6 }}>
                            {exp.technologies.map((tech) => (
                              <span key={tech} className="dev-chip dev-chip--blue">
                                {tech}
                              </span>
                            ))}
                          </div>
                        )}
                        {exp.link_url && (
                          <a
                            href={exp.link_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="dev-modal-link"
                          >
                            <ExternalLink size={13} aria-hidden="true" />
                            <span>View Project Link</span>
                          </a>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {(selectedDev.portfolio_links?.github ||
                selectedDev.portfolio_links?.linkedin ||
                selectedDev.portfolio_links?.portfolio) && (
                <div className="dev-modal-section">
                  <h4>
                    <Globe size={15} style={{ display: 'inline', marginRight: 6, verticalAlign: '-2px' }} aria-hidden="true" />
                    Public Links
                  </h4>
                  <div className="dev-modal-links-row">
                    {selectedDev.portfolio_links.github && (
                      <a
                        href={selectedDev.portfolio_links.github}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="dev-modal-link-pill"
                      >
                        <ExternalLink size={13} aria-hidden="true" />
                        <span>GitHub</span>
                      </a>
                    )}
                    {selectedDev.portfolio_links.linkedin && (
                      <a
                        href={selectedDev.portfolio_links.linkedin}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="dev-modal-link-pill"
                      >
                        <ExternalLink size={13} aria-hidden="true" />
                        <span>LinkedIn</span>
                      </a>
                    )}
                    {selectedDev.portfolio_links.portfolio && (
                      <a
                        href={selectedDev.portfolio_links.portfolio}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="dev-modal-link-pill"
                      >
                        <ExternalLink size={13} aria-hidden="true" />
                        <span>Portfolio</span>
                      </a>
                    )}
                  </div>
                </div>
              )}

              <div className="dev-modal-stats-row">
                {selectedDev.stats && (
                  <div className="dev-readonly-stat">
                    <span className="dev-readonly-stat__label">Public Statistics</span>
                    <span className="dev-readonly-stat__val">
                      {selectedDev.stats.completed_projects ?? 0} Completed Projects
                    </span>
                  </div>
                )}
                <div className="dev-readonly-stat">
                  <span className="dev-readonly-stat__label">Public Recent Activity</span>
                  <span className="dev-hint">
                    {selectedDev.empty_activity_message || 'No public recent activity yet'}
                  </span>
                </div>
              </div>
            </div>

            <div className="dev-modal-foot">
              <button
                type="button"
                className="btn-bubble btn-bubble--navy"
                onClick={() => {
                  const targetName = selectedDev.username
                  setSelectedDev(null)
                  handleOpenInviteModal(targetName)
                }}
              >
                <Send size={14} aria-hidden="true" />
                <span>Invite to Project</span>
              </button>
              <button
                type="button"
                className="btn-bubble btn-bubble--outline"
                onClick={() => setSelectedDev(null)}
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Invite Developer to Active Project Modal */}
      {inviteTarget && (
        <div
          className="dev-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="invite-dev-modal-title"
          onClick={() => !sendingInvite && setInviteTarget('')}
        >
          <div className="dev-modal-card" style={{ maxWidth: 520 }} onClick={(e) => e.stopPropagation()}>
            <div className="dev-modal-head">
              <div>
                <h3 id="invite-dev-modal-title" className="dev-modal-title">
                  Invite {inviteTarget}
                </h3>
                <p className="dev-modal-headline">
                  Select an unassigned ACTIVE project and optionally include an introduction note.
                </p>
              </div>
              <button
                type="button"
                className="dash-icon-btn"
                onClick={() => setInviteTarget('')}
                disabled={sendingInvite}
                aria-label="Close invitation modal"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>

            <form className="dev-modal-body" onSubmit={handleSendInvite}>
              {inviteError && (
                <div className="auth-alert auth-alert--error" role="alert">
                  <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
                  <span>{inviteError}</span>
                </div>
              )}

              {loadingInviteProjects ? (
                <div className="dash-loading-card" role="status">
                  <Loader2 size={20} className="spin-icon" aria-hidden="true" />
                  <span>Checking your ACTIVE projects...</span>
                </div>
              ) : inviteProjects.length === 0 ? (
                <div className="dash-empty-box">
                  <Info size={24} aria-hidden="true" />
                  <strong>No Unassigned ACTIVE Projects</strong>
                  <p>
                    Only ACTIVE projects without an accepted developer can send invitations. Publish a
                    project first in New Project.
                  </p>
                  {onOpenNewProject && (
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy"
                      onClick={() => {
                        setInviteTarget('')
                        onOpenNewProject()
                      }}
                    >
                      Go to New Project
                    </button>
                  )}
                </div>
              ) : (
                <div className="dev-form">
                  <div className="dev-field">
                    <label htmlFor="invite-project-select" className="dev-label">
                      Select ACTIVE Project
                    </label>
                    <select
                      id="invite-project-select"
                      className="dev-input"
                      value={selectedProjectId}
                      onChange={(e) => setSelectedProjectId(e.target.value)}
                    >
                      {inviteProjects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.title} ({p.category || 'General'})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="dev-field">
                    <label htmlFor="invite-msg-box" className="dev-label">
                      Invitation Message (Optional)
                    </label>
                    <textarea
                      id="invite-msg-box"
                      rows={3}
                      className="dev-input dev-textarea"
                      placeholder="Share context on timelines or what help you are looking for..."
                      value={inviteMessage}
                      onChange={(e) => setInviteMessage(e.target.value)}
                      maxLength={1000}
                    />
                  </div>

                  <div className="dev-modal-foot" style={{ paddingInline: 0, paddingBottom: 0 }}>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline"
                      onClick={() => setInviteTarget('')}
                      disabled={sendingInvite}
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="btn-bubble btn-bubble--navy"
                      disabled={sendingInvite || !selectedProjectId}
                    >
                      <Send size={14} aria-hidden="true" />
                      <span>{sendingInvite ? 'Sending...' : 'Send Invitation'}</span>
                    </button>
                  </div>
                </div>
              )}
            </form>
          </div>
        </div>
      )}
    </motion.section>
  )
}

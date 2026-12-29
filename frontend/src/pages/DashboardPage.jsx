import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import {
  Activity,
  AlertCircle,
  Bell,
  BrainCircuit,
  CalendarClock,
  CheckCircle2,
  Clock3,
  FileCheck2,
  FolderKanban,
  FolderPlus,
  HelpCircle,
  Inbox,
  LayoutDashboard,
  Loader2,
  Lock,
  LogOut,
  Mail,
  Menu,
  MessageSquare,
  Send,
  Settings,
  ShieldCheck,
  Sparkles,
  UserCircle2,
  Users,
  X,
  XCircle,
} from 'lucide-react'
import { SparkleEffect } from '../components/SparkleEffect'
import { useAuth } from '../context/AuthContext'
import { authApi } from '../services/api'
import { BrandMark } from '../shared/BrandMark'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import './DashboardPage.css'

const AiAnalysisPanel = lazy(() =>
  import('../components/dashboard/AiAnalysisPanel').then((m) => ({ default: m.AiAnalysisPanel })),
)
const DeveloperProfileEditor = lazy(() =>
  import('../components/dashboard/DeveloperProfileEditor').then((m) => ({
    default: m.DeveloperProfileEditor,
  })),
)
const FindDevelopersPanel = lazy(() =>
  import('../components/dashboard/FindDevelopersPanel').then((m) => ({
    default: m.FindDevelopersPanel,
  })),
)
const InvitationsPanel = lazy(() =>
  import('../components/dashboard/InvitationsPanel').then((m) => ({ default: m.InvitationsPanel })),
)
const ProjectsPanel = lazy(() =>
  import('../components/dashboard/ProjectsPanel').then((m) => ({ default: m.ProjectsPanel })),
)
const BriefsSection = lazy(() =>
  import('../components/dashboard/WorkspacePanel').then((m) => ({ default: m.BriefsSection })),
)
const ClarificationsSection = lazy(() =>
  import('../components/dashboard/WorkspacePanel').then((m) => ({
    default: m.ClarificationsSection,
  })),
)
const MessagesSection = lazy(() =>
  import('../components/dashboard/WorkspacePanel').then((m) => ({ default: m.MessagesSection })),
)
const SharedWorkspaceModal = lazy(() =>
  import('../components/dashboard/WorkspacePanel').then((m) => ({
    default: m.SharedWorkspaceModal,
  })),
)

function PanelSuspenseFallback() {
  return (
    <div className="dash-loading-card" role="status" aria-live="polite">
      <Loader2 size={20} className="spin-icon" aria-hidden="true" />
      <span>Loading module...</span>
    </div>
  )
}

const CLIENT_SIDEBAR_ITEMS = [
  { id: 'overview', label: 'Overview', Icon: LayoutDashboard },
  { id: 'new-project', label: 'New Project', Icon: FolderPlus },
  { id: 'my-projects', label: 'My Projects', Icon: FolderKanban },
  { id: 'find-developers', label: 'Find Developers', Icon: Users },
  { id: 'invited-developers', label: 'Invited Developers', Icon: Send },
  { id: 'clarifications', label: 'Clarifications', Icon: HelpCircle },
  { id: 'project-briefs', label: 'Project Briefs', Icon: FileCheck2 },
  { id: 'messages', label: 'Messages', Icon: MessageSquare },
  { id: 'my-profile', label: 'My Profile', Icon: UserCircle2 },
  { id: 'settings', label: 'Settings', Icon: Settings },
]

const DEVELOPER_SIDEBAR_ITEMS = [
  { id: 'overview', label: 'Overview', Icon: LayoutDashboard },
  { id: 'incoming-invitations', label: 'Incoming Invitations', Icon: Inbox },
  { id: 'my-projects', label: 'My Projects', Icon: FolderKanban },
  { id: 'ai-analysis', label: 'AI Analysis', Icon: BrainCircuit },
  { id: 'clarifications', label: 'Clarifications', Icon: HelpCircle },
  { id: 'project-briefs', label: 'Project Briefs', Icon: FileCheck2 },
  { id: 'messages', label: 'Messages', Icon: MessageSquare },
  { id: 'my-developer-profile', label: 'My Developer Profile', Icon: UserCircle2 },
  { id: 'settings', label: 'Settings', Icon: Settings },
]

const PLANNED_DETAILS = {}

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

export function DashboardPage({ expectedRole }) {
  const shouldReduceMotion = useReducedMotion()
  const navigate = useNavigate()
  const { accessToken, user, clearSession, logout } = useAuth()
  const { bursts, triggerBurst } = useSparkleBursts()

  const [activeTab, setActiveTab] = useState('overview')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const [dashboardData, setDashboardData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [loggingOut, setLoggingOut] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [unreadNotifications, setUnreadNotifications] = useState(0)
  const [workspaceProjectId, setWorkspaceProjectId] = useState('')
  const notifRef = useRef(null)

  useEffect(() => {
    if (!notifOpen) return undefined
    const handleOutside = (event) => {
      if (notifRef.current && !notifRef.current.contains(event.target)) {
        setNotifOpen(false)
      }
    }
    const handleEsc = (event) => {
      if (event.key === 'Escape') {
        setNotifOpen(false)
      }
    }
    document.addEventListener('pointerdown', handleOutside)
    document.addEventListener('keydown', handleEsc)
    return () => {
      document.removeEventListener('pointerdown', handleOutside)
      document.removeEventListener('keydown', handleEsc)
    }
  }, [notifOpen])

  const fetchNotifications = useCallback(
    () =>
      authApi
        .listNotifications(accessToken)
        .then((res) => {
          setNotifications(res.notifications || [])
          setUnreadNotifications(res.unread_count ?? 0)
        })
        .catch(() => {}),
    [accessToken],
  )

  const applyDashboardPayload = useCallback((res) => {
    setDashboardData(res)
    if (Array.isArray(res?.overview?.recent_notifications)) {
      setNotifications(res.overview.recent_notifications)
      setUnreadNotifications(res.overview.unread_notifications ?? 0)
    }
    setLoading(false)
  }, [])

  const fetchDashboard = useCallback(
    () => {
      const fetcher =
        expectedRole === 'developer' ? authApi.developerDashboard : authApi.clientDashboard

      return fetcher(accessToken)
        .then(applyDashboardPayload)
        .catch((err) => {
          if (err?.status === 401 || err?.status === 404) {
            clearSession()
            navigate('/login', {
              replace: true,
              state: {
                notice: 'Your session is no longer valid. Please sign in and verify OTP again.',
                noticeType: 'info',
              },
            })
            return
          }
          if (err?.status === 403) {
            const ownRole = user?.role
            if (ownRole === 'developer' && expectedRole !== 'developer') {
              navigate('/developer/dashboard', { replace: true })
              return
            }
            if (ownRole === 'client' && expectedRole !== 'client') {
              navigate('/client/dashboard', { replace: true })
              return
            }
            clearSession()
            navigate('/login', {
              replace: true,
              state: { notice: err.message, noticeType: 'info' },
            })
            return
          }
          setErrorMsg(err?.message || 'Unable to load dashboard right now.')
          setLoading(false)
        })
    },
    [accessToken, applyDashboardPayload, clearSession, expectedRole, navigate, user?.role],
  )

  useEffect(() => {
    let active = true
    const fetcher =
      expectedRole === 'developer' ? authApi.developerDashboard : authApi.clientDashboard

    fetcher(accessToken)
      .then((res) => {
        if (!active) return
        applyDashboardPayload(res)
      })
      .catch((err) => {
        if (!active) return
        if (err?.status === 401 || err?.status === 404) {
          clearSession()
          navigate('/login', {
            replace: true,
            state: {
              notice: 'Your session is no longer valid. Please sign in and verify OTP again.',
              noticeType: 'info',
            },
          })
          return
        }
        if (err?.status === 403) {
          const ownRole = user?.role
          if (ownRole === 'developer' && expectedRole !== 'developer') {
            navigate('/developer/dashboard', { replace: true })
            return
          }
          if (ownRole === 'client' && expectedRole !== 'client') {
            navigate('/client/dashboard', { replace: true })
            return
          }
          clearSession()
          navigate('/login', {
            replace: true,
            state: { notice: err.message, noticeType: 'info' },
          })
          return
        }
        setErrorMsg(err?.message || 'Unable to load dashboard right now.')
        setLoading(false)
      })

    return () => {
      active = false
    }
  }, [accessToken, applyDashboardPayload, clearSession, expectedRole, navigate, user?.role])

  const handleLogout = async (event) => {
    if (loggingOut) return
    triggerBurst(event)
    setLoggingOut(true)
    await logout()
    navigate('/login', {
      replace: true,
      state: {
        notice: 'You have been signed out safely.',
        noticeType: 'success',
      },
    })
  }

  const profile = dashboardData?.profile || user || {}
  const role = dashboardData?.role || expectedRole || profile.role || 'client'
  const isDeveloper = role === 'developer'
  const roleDisplay = isDeveloper ? 'DEVELOPER' : 'CLIENT'
  const username = profile.username || 'User'
  const email = profile.email || ''
  const sidebarItems = isDeveloper ? DEVELOPER_SIDEBAR_ITEMS : CLIENT_SIDEBAR_ITEMS
  const overview = dashboardData?.overview || {}

  const statCards = isDeveloper
    ? [
        {
          label: 'Accepted Projects',
          value: overview.accepted_projects ?? 0,
          Icon: FolderKanban,
          tone: 'navy',
        },
        {
          label: 'Completed Projects',
          value: overview.completed_projects ?? 0,
          Icon: CheckCircle2,
          tone: 'orange',
        },
        {
          label: 'Pending Projects',
          value: overview.pending_projects ?? 0,
          Icon: Clock3,
          tone: 'navy',
        },
        {
          label: 'New Invitations',
          value: overview.new_invitations ?? 0,
          Icon: Inbox,
          tone: 'orange',
        },
        {
          label: 'Declined Invitations',
          value: overview.declined_invitations ?? 0,
          Icon: XCircle,
          tone: 'navy',
        },
      ]
    : [
        {
          label: 'Total Projects',
          value: overview.total_projects ?? 0,
          Icon: FolderKanban,
          tone: 'navy',
        },
        {
          label: 'Active Projects',
          value: overview.active_projects ?? 0,
          Icon: Activity,
          tone: 'orange',
        },
        {
          label: 'Completed Projects',
          value: overview.completed_projects ?? 0,
          Icon: CheckCircle2,
          tone: 'navy',
        },
        {
          label: 'Pending Invitations',
          value: overview.pending_invitations ?? 0,
          Icon: Send,
          tone: 'orange',
        },
      ]

  const plannedDetail = PLANNED_DETAILS[activeTab]

  return (
    <div className="dash-shell">
      {/* Mobile top bar */}
      <header className="dash-mobile-bar">
        <Link to="/" className="dash-mobile-brand" aria-label="ClarifyAI Home">
          <BrandMark size={32} />
        </Link>

        <div className="dash-mobile-bar__right">
          <span className="dash-role-pill">{roleDisplay}</span>
          <button
            type="button"
            className="dash-menu-btn"
            onClick={() => setSidebarOpen((prev) => !prev)}
            aria-expanded={sidebarOpen}
            aria-label={sidebarOpen ? 'Close dashboard menu' : 'Open dashboard menu'}
          >
            {sidebarOpen ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
          </button>
        </div>
      </header>

      {sidebarOpen && (
        <div
          className="dash-backdrop"
          aria-hidden="true"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Shared Sidebar */}
      <aside className={`dash-sidebar ${sidebarOpen ? 'dash-sidebar--open' : ''}`}>
        <div className="dash-sidebar__top">
          <Link to="/" className="dash-logo-link" aria-label="ClarifyAI Home">
            <BrandMark size={36} showTagline />
          </Link>

          <div className="dash-user-chip">
            <div className="dash-user-chip__avatar" aria-hidden="true">
              {username.slice(0, 1).toUpperCase()}
            </div>
            <div className="dash-user-chip__meta">
              <div className="dash-user-chip__name">{username}</div>
              <div className="dash-user-chip__email">{email}</div>
            </div>
            <span className="dash-role-pill dash-role-pill--sm">{roleDisplay}</span>
          </div>

          <nav className="dash-nav" aria-label={`${roleDisplay} dashboard navigation`}>
            {sidebarItems.map((tab) => {
              const IconComponent = tab.Icon
              const isActive = activeTab === tab.id
              return (
                <button
                  key={tab.id}
                  type="button"
                  className={`dash-nav-item ${isActive ? 'dash-nav-item--active' : ''}`}
                  onClick={() => {
                    setActiveTab(tab.id)
                    setSidebarOpen(false)
                  }}
                >
                  <span className="dash-nav-item__left">
                    <IconComponent size={17} aria-hidden="true" />
                    <span>{tab.label}</span>
                  </span>
                  {tab.badge && <span className="dash-planned-pill">{tab.badge}</span>}
                </button>
              )
            })}
          </nav>
        </div>

        <div className="dash-sidebar__bottom">
          <motion.button
            type="button"
            className="btn-bubble btn-bubble--outline dash-logout-btn"
            onClick={handleLogout}
            disabled={loggingOut}
            whileHover={shouldReduceMotion ? undefined : { scale: 1.02 }}
            whileTap={shouldReduceMotion ? undefined : { scale: 0.96 }}
          >
            {loggingOut ? (
              <Loader2 size={17} className="spin-icon" aria-hidden="true" />
            ) : (
              <LogOut size={17} aria-hidden="true" />
            )}
            <span>{loggingOut ? 'Logging out...' : 'Logout'}</span>
            <SparkleEffect bursts={bursts} />
          </motion.button>
        </div>
      </aside>

      {/* Main Content Area */}
      <main id="main-content" className="dash-main">
        {/* Shared Top Navigation Bar */}
        <motion.div
          className="dash-header-card"
          initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 14 }}
          animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
        >
          <div className="dash-header-card__left">
            <div className="dash-header-badges">
              <span className="dash-verified-pill">
                <ShieldCheck size={14} aria-hidden="true" />
                <span>OTP-Verified Session</span>
              </span>
              <span className="dash-role-pill">{roleDisplay} DASHBOARD</span>
            </div>
            <h1 className="dash-welcome-title">
              {dashboardData?.welcome_message || `Welcome back, ${username}!`}
            </h1>
            <p className="dash-welcome-subtitle">
              Signed in as <strong>{email}</strong>
            </p>
          </div>

          <div className="dash-topbar-actions">
            <div className="dash-notif-wrap" ref={notifRef}>
              <button
                type="button"
                className="dash-icon-btn"
                onClick={() => {
                  const opening = !notifOpen
                  setNotifOpen(opening)
                  if (opening) {
                    fetchNotifications()
                  }
                }}
                aria-expanded={notifOpen}
                aria-label="Notifications"
              >
                <Bell size={18} aria-hidden="true" />
                {unreadNotifications > 0 && (
                  <span className="dash-notif-badge">{unreadNotifications}</span>
                )}
              </button>
              {notifOpen && (
                <div className="dash-notif-popover" role="status">
                  <div className="dash-notif-popover__head">
                    <strong>Notifications ({unreadNotifications} unread)</strong>
                    {unreadNotifications > 0 && (
                      <button
                        type="button"
                        className="proj-tab-btn"
                        style={{ padding: '4px 10px', fontSize: '0.74rem' }}
                        onClick={async () => {
                          await authApi.markAllNotificationsRead(accessToken).catch(() => {})
                          fetchNotifications()
                        }}
                      >
                        Mark all read
                      </button>
                    )}
                  </div>
                  {notifications.length === 0 ? (
                    <p className="dash-notif-popover__body">No notifications yet.</p>
                  ) : (
                    <div className="dash-notif-list">
                      {notifications.slice(0, 10).map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className={`dash-notif-item ${!item.is_read ? 'dash-notif-item--unread' : ''}`}
                          onClick={async () => {
                            if (!item.is_read) {
                              await authApi.markNotificationRead(accessToken, item.id).catch(() => {})
                              fetchNotifications()
                            }
                            if (item.target_tab) {
                              setActiveTab(item.target_tab)
                            }
                            setNotifOpen(false)
                          }}
                        >
                          <strong>{item.title}</strong>
                          {item.body && <span>{item.body}</span>}
                          <small>{formatDateTime(item.created_at)}</small>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            <Link to="/" className="dash-home-link">
              ClarifyAI Home
            </Link>
          </div>
        </motion.div>

        {errorMsg && (
          <div className="auth-alert auth-alert--error" role="alert">
            <AlertCircle size={18} className="auth-alert__icon" aria-hidden="true" />
            <span>{errorMsg}</span>
          </div>
        )}

        {loading ? (
          <div className="dash-loading-card" role="status" aria-live="polite">
            <Loader2 size={24} className="spin-icon" aria-hidden="true" />
            <span>Loading your {roleDisplay.toLowerCase()} workspace...</span>
          </div>
        ) : (
          <div className="dash-sections">
            {activeTab === 'overview' && (
              <>
                <motion.section
                  className={`dash-overview-grid ${
                    isDeveloper ? 'dash-overview-grid--dev' : 'dash-overview-grid--client'
                  }`}
                  initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
                  animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                  transition={{ duration: 0.35 }}
                  aria-label={`${roleDisplay} statistics`}
                >
                  {statCards.map((card) => {
                    const CardIcon = card.Icon
                    return (
                      <article key={card.label} className="dash-stat-card">
                        <div className={`dash-stat-card__icon dash-stat-card__icon--${card.tone}`}>
                          <CardIcon size={19} aria-hidden="true" />
                        </div>
                        <div className="dash-stat-card__label">{card.label}</div>
                        <div className="dash-stat-card__value">{card.value}</div>
                      </article>
                    )
                  })}
                </motion.section>

                  <div className="dash-empty-grid">
                  <section className="dash-panel" aria-labelledby="recent-projects-heading">
                    <div className="dash-panel__head">
                      <div>
                        <h2 id="recent-projects-heading" className="dash-panel__title">
                          Recent Projects
                        </h2>
                        <p className="dash-panel__subtitle">
                          {isDeveloper
                            ? 'Latest accepted projects from your ClarifyAI database.'
                            : 'Latest projects created in your ClarifyAI workspace.'}
                        </p>
                      </div>
                      <button
                        type="button"
                        className="dash-role-pill dash-role-pill--sm"
                        style={{ border: 0, cursor: 'pointer' }}
                        onClick={() => setActiveTab('my-projects')}
                      >
                        View All
                      </button>
                    </div>
                    {overview.recent_projects?.length > 0 ? (
                      <div className="dash-overview-list">
                        {overview.recent_projects.map((rp) => (
                          <div key={rp.id} className="dash-overview-row">
                            <div className="dash-overview-row__main">
                              <strong>{rp.title}</strong>
                              <small>
                                {rp.category || 'General'}
                                {rp.counterpart_username
                                  ? ` • ${isDeveloper ? 'Client' : 'Developer'}: ${rp.counterpart_username}`
                                  : isDeveloper
                                    ? ''
                                    : ' • Unassigned'}
                              </small>
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <span
                                className={`proj-status-pill proj-status-pill--${(
                                  rp.status || 'active'
                                ).toLowerCase()}`}
                              >
                                {rp.status}
                              </span>
                              <button
                                type="button"
                                className="proj-tab-btn"
                                style={{ padding: '4px 10px', fontSize: '0.75rem' }}
                                onClick={() => setWorkspaceProjectId(rp.id)}
                              >
                                Workspace
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="dash-empty-box">
                        <FolderKanban size={24} aria-hidden="true" />
                        <p>{overview.empty_projects_message || 'No projects yet'}</p>
                      </div>
                    )}
                  </section>

                  <section className="dash-panel" aria-labelledby="recent-activity-heading">
                    <div className="dash-panel__head">
                      <div>
                        <h2 id="recent-activity-heading" className="dash-panel__title">
                          Recent Activity
                        </h2>
                        <p className="dash-panel__subtitle">
                          Real project status changes, invitations, and completion events.
                        </p>
                      </div>
                      <span className="dash-role-pill dash-role-pill--sm">Live DB</span>
                    </div>
                    {overview.recent_activity?.length > 0 ? (
                      <div className="dash-overview-list">
                        {overview.recent_activity.map((act) => (
                          <div key={act.id} className="dash-overview-row">
                            <div className="dash-overview-row__main">
                              <strong>
                                {act.project_title} — {act.event_type}
                              </strong>
                              <small>
                                {act.actor_username} • {formatDateTime(act.created_at)}
                              </small>
                            </div>
                            <span
                              className={`proj-status-pill proj-status-pill--${(
                                act.new_status || 'active'
                              ).toLowerCase()}`}
                            >
                              {act.new_status}
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="dash-empty-box">
                        <Activity size={24} aria-hidden="true" />
                        <p>{overview.empty_activity_message || 'No recent activity yet'}</p>
                      </div>
                    )}
                  </section>
                </div>

                <section className="dash-panel" aria-labelledby="quick-actions-heading">
                  <div className="dash-panel__head">
                    <div>
                      <h2 id="quick-actions-heading" className="dash-panel__title">
                        {isDeveloper ? 'Workspace Modules' : 'Quick Actions'}
                      </h2>
                      <p className="dash-panel__subtitle">
                        Upcoming collaboration and AI capabilities are clearly marked Planned until their phase is enabled.
                      </p>
                    </div>
                  </div>
                  <div className="dash-quick-grid">
                    {isDeveloper ? (
                      <>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('incoming-invitations')}
                        >
                          <span>Incoming Invitations</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('my-projects')}
                        >
                          <span>My Projects</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('ai-analysis')}
                        >
                          <span>AI Analysis — {dashboardData?.ai_analysis?.status || 'Ready'}</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('my-developer-profile')}
                        >
                          <span>My Developer Profile</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('new-project')}
                        >
                          <span>New Project</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('my-projects')}
                        >
                          <span>My Projects</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('find-developers')}
                        >
                          <span>Find Developers</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                        <button
                          type="button"
                          className="dash-quick-card"
                          onClick={() => setActiveTab('my-profile')}
                        >
                          <span>My Profile</span>
                          <span className="dash-role-pill dash-role-pill--sm">Active</span>
                        </button>
                      </>
                    )}
                  </div>
                </section>
              </>
            )}

            <Suspense fallback={<PanelSuspenseFallback />}>
              {activeTab === 'new-project' && !isDeveloper && (
                <ProjectsPanel
                  mode="create"
                  role="client"
                  accessToken={accessToken}
                  onProjectsChanged={() => fetchDashboard(false)}
                />
              )}

              {activeTab === 'my-projects' && (
                <ProjectsPanel
                  mode="list"
                  role={role}
                  accessToken={accessToken}
                  onProjectsChanged={() => fetchDashboard(false)}
                  onOpenFindDevelopers={() => setActiveTab('find-developers')}
                  onOpenWorkspace={(pid) => setWorkspaceProjectId(pid)}
                />
              )}

              {activeTab === 'clarifications' && (
                <ClarificationsSection
                  accessToken={accessToken}
                  role={role}
                  onUpdated={() => fetchDashboard()}
                />
              )}

              {activeTab === 'project-briefs' && (
                <BriefsSection
                  accessToken={accessToken}
                  role={role}
                  onUpdated={() => fetchDashboard()}
                />
              )}

              {activeTab === 'messages' && (
                <MessagesSection
                  accessToken={accessToken}
                  role={role}
                  onUpdated={() => fetchDashboard()}
                />
              )}

              {activeTab === 'invited-developers' && !isDeveloper && (
                <InvitationsPanel
                  role="client"
                  accessToken={accessToken}
                  onInvitationsChanged={() => fetchDashboard(false)}
                />
              )}

              {activeTab === 'incoming-invitations' && isDeveloper && (
                <InvitationsPanel
                  role="developer"
                  accessToken={accessToken}
                  onInvitationsChanged={() => fetchDashboard(false)}
                />
              )}

              {activeTab === 'find-developers' && !isDeveloper && (
                <FindDevelopersPanel
                  accessToken={accessToken}
                  onInvited={() => fetchDashboard(false)}
                  onOpenNewProject={() => setActiveTab('new-project')}
                />
              )}

              {activeTab === 'my-developer-profile' && isDeveloper && (
                <DeveloperProfileEditor accessToken={accessToken} username={username} />
              )}

              {activeTab === 'ai-analysis' && isDeveloper && (
                <AiAnalysisPanel
                  accessToken={accessToken}
                  onUpdated={() => fetchDashboard()}
                />
              )}
            </Suspense>

            {activeTab === 'my-profile' && !isDeveloper && (
              <motion.section
                className="dash-panel"
                initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
                animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.35 }}
                aria-labelledby="client-profile-heading"
              >
                <div className="dash-panel__head">
                  <div>
                    <h2 id="client-profile-heading" className="dash-panel__title">
                      My Profile
                    </h2>
                    <p className="dash-panel__subtitle">
                      Account details verified by Supabase Row Level Security. Account role cannot be edited.
                    </p>
                  </div>
                  <span className="dash-role-pill">{roleDisplay}</span>
                </div>

                <dl className="dash-profile-list">
                  <div className="dash-profile-row">
                    <dt>Username</dt>
                    <dd>{username}</dd>
                  </div>
                  <div className="dash-profile-row">
                    <dt>Account Email</dt>
                    <dd>{email}</dd>
                  </div>
                  <div className="dash-profile-row">
                    <dt>Assigned Role (Read-Only)</dt>
                    <dd>{roleDisplay}</dd>
                  </div>
                  <div className="dash-profile-row">
                    <dt>Account Created (IST)</dt>
                    <dd>{formatDateTime(profile.created_at)}</dd>
                  </div>
                  <div className="dash-profile-row">
                    <dt>OTP Verified At (IST)</dt>
                    <dd>{formatDateTime(dashboardData?.security?.verified_at)}</dd>
                  </div>
                  <div className="dash-profile-row">
                    <dt>Profile Editing &amp; Preferences</dt>
                    <dd>
                      <span className="dash-planned-pill">Planned</span>
                    </dd>
                  </div>
                </dl>
              </motion.section>
            )}

            {activeTab === 'settings' && (
              <motion.section
                className="dash-panel"
                initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
                animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.35 }}
                aria-labelledby="settings-heading"
              >
                <div className="dash-panel__head">
                  <div>
                    <h2 id="settings-heading" className="dash-panel__title">
                      Settings &amp; Account Security
                    </h2>
                    <p className="dash-panel__subtitle">
                      Manage your verified session or review upcoming security and preference controls.
                    </p>
                  </div>
                </div>

                <div className="dash-settings-list">
                  <div className="dash-settings-item">
                    <div className="dash-settings-item__info">
                      <span className="dash-settings-item__icon" aria-hidden="true">
                        <Mail size={18} />
                      </span>
                      <div>
                        <div className="dash-settings-item__title">Verified Account</div>
                        <div className="dash-settings-item__desc">
                          {username} ({email}) — {roleDisplay}
                        </div>
                      </div>
                    </div>
                    <span className="dash-role-pill dash-role-pill--sm">Verified</span>
                  </div>

                  <div className="dash-settings-item">
                    <div className="dash-settings-item__info">
                      <span className="dash-settings-item__icon" aria-hidden="true">
                        <Lock size={18} />
                      </span>
                      <div>
                        <div className="dash-settings-item__title">Change Password</div>
                        <div className="dash-settings-item__desc">
                          In-dashboard password change (requiring current password and ending other sessions) is planned for an upcoming phase. You can still use Forgot Password on the Login page.
                        </div>
                      </div>
                    </div>
                    <span className="dash-planned-pill">Planned</span>
                  </div>

                  <div className="dash-settings-item">
                    <div className="dash-settings-item__info">
                      <span className="dash-settings-item__icon" aria-hidden="true">
                        <Bell size={18} />
                      </span>
                      <div>
                        <div className="dash-settings-item__title">Notification &amp; Privacy Preferences</div>
                        <div className="dash-settings-item__desc">
                          Email notification toggles and visibility preferences will become available in upcoming phases.
                        </div>
                      </div>
                    </div>
                    <span className="dash-planned-pill">Planned</span>
                  </div>

                  <div className="dash-settings-item">
                    <div className="dash-settings-item__info">
                      <span className="dash-settings-item__icon" aria-hidden="true">
                        <CalendarClock size={18} />
                      </span>
                      <div>
                        <div className="dash-settings-item__title">Sign Out of Verified Session</div>
                        <div className="dash-settings-item__desc">
                          Removes your current session from verified_sessions and returns you to Login.
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--outline"
                      onClick={handleLogout}
                      disabled={loggingOut}
                    >
                      <LogOut size={16} aria-hidden="true" />
                      <span>{loggingOut ? 'Logging out...' : 'Logout'}</span>
                    </button>
                  </div>
                </div>
              </motion.section>
            )}

            {plannedDetail && (
              <motion.section
                className="dash-panel"
                initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
                animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
                transition={{ duration: 0.35 }}
                aria-labelledby="planned-section-heading"
              >
                <div className="dash-panel__head">
                  <div className="dash-panel__title-group">
                    <span className="dash-panel__icon" aria-hidden="true">
                      <Sparkles size={20} />
                    </span>
                    <div>
                      <h2 id="planned-section-heading" className="dash-panel__title">
                        {plannedDetail.title}
                      </h2>
                      <p className="dash-panel__subtitle">
                        {plannedDetail.isAiNotice
                          ? 'AI service coming soon'
                          : plannedDetail.description}
                      </p>
                    </div>
                  </div>
                  <span className="dash-planned-pill dash-planned-pill--lg">
                    {plannedDetail.phase}
                  </span>
                </div>

                <div className="dash-empty-box">
                  {plannedDetail.isAiNotice ? (
                    <>
                      <BrainCircuit size={28} aria-hidden="true" />
                      <strong>AI service coming soon</strong>
                      <p>
                        Developer-controlled AI requirement analysis, PDF report generation, and final project briefs will be connected in Phase 5.
                      </p>
                    </>
                  ) : (
                    <>
                      <Sparkles size={24} aria-hidden="true" />
                      <strong>{plannedDetail.title} is Planned</strong>
                      <p>
                        This section will be unlocked once its phase is built and verified against the database.
                      </p>
                    </>
                  )}
                </div>
              </motion.section>
            )}
          </div>
        )}
        {workspaceProjectId && (
          <Suspense fallback={<PanelSuspenseFallback />}>
            <SharedWorkspaceModal
              accessToken={accessToken}
              role={role}
              projectId={workspaceProjectId}
              onClose={() => setWorkspaceProjectId('')}
              onUpdated={() => fetchDashboard()}
            />
          </Suspense>
        )}
      </main>
    </div>
  )
}

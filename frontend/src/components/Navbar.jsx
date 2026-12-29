import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { ArrowRight, LayoutDashboard, LogOut, Menu, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { BrandMark } from '../shared/BrandMark'
import { scrollToSection } from '../shared/scrollToSection'
import { useMagneticHover } from '../shared/useMagneticHover'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import { SparkleEffect } from './SparkleEffect'
import './Navbar.css'

const NAV_ITEMS = [
  { label: 'Home', id: 'home' },
  { label: 'How It Works', id: 'how-it-works' },
  { label: 'Technology', id: 'technology' },
  { label: 'Our Vision', id: 'vision' },
]

export function Navbar() {
  const shouldReduceMotion = useReducedMotion()
  const location = useLocation()
  const navigate = useNavigate()
  const { isAuthenticated, dashboardPath, logout } = useAuth()

  const [scrolled, setScrolled] = useState(false)
  const [activeId, setActiveId] = useState('home')
  const [mobileOpen, setMobileOpen] = useState(false)
  const { bursts, triggerBurst } = useSparkleBursts()
  const ctaMagnetic = useMagneticHover(4.5)

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 18)
      if (location.pathname === '/') {
        if (window.scrollY < 120) {
          setActiveId('home')
        } else if (
          window.innerHeight + window.scrollY >=
          document.documentElement.scrollHeight - 60
        ) {
          setActiveId('vision')
        }
      }
    }
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [location.pathname])

  useEffect(() => {
    if (location.pathname !== '/') return undefined
    const sections = NAV_ITEMS.map((item) => document.getElementById(item.id)).filter(Boolean)
    if (sections.length === 0) return undefined

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)
        if (visible.length > 0) {
          setActiveId(visible[0].target.id)
        }
      },
      {
        rootMargin: '-28% 0px -48% 0px',
        threshold: [0.15, 0.35, 0.6],
      },
    )

    sections.forEach((section) => observer.observe(section))
    return () => observer.disconnect()
  }, [location.pathname])

  const handleNavClick = (event, sectionId) => {
    event.preventDefault()
    setActiveId(sectionId)
    setMobileOpen(false)
    if (location.pathname === '/') {
      scrollToSection(sectionId, Boolean(shouldReduceMotion))
    } else {
      navigate(`/#${sectionId}`)
    }
  }

  const handleLoginClick = () => {
    setMobileOpen(false)
    navigate('/login')
  }

  const handleGetStarted = (event) => {
    triggerBurst(event)
    setMobileOpen(false)
    navigate(isAuthenticated ? dashboardPath || '/dashboard' : '/register')
  }

  const handleLogoutClick = async () => {
    setMobileOpen(false)
    await logout()
    navigate('/login')
  }

  return (
    <header className={`navbar-header ${scrolled ? 'navbar-header--scrolled' : ''}`}>
      <div className="container">
        <div className="navbar-pill">
          <a
            href="/#home"
            className="navbar-brand"
            aria-label="ClarifyAI Home"
            onClick={(e) => handleNavClick(e, 'home')}
          >
            <BrandMark size={36} />
          </a>

          <nav className="navbar-links" aria-label="Primary navigation">
            {NAV_ITEMS.map((item) => {
              const isActive = location.pathname === '/' && activeId === item.id
              return (
                <a
                  key={item.id}
                  href={`/#${item.id}`}
                  className={`navbar-link ${isActive ? 'navbar-link--active' : ''}`}
                  aria-current={isActive ? 'location' : undefined}
                  onClick={(e) => handleNavClick(e, item.id)}
                >
                  {isActive && (
                    <motion.span
                      layoutId="navbar-active-pill"
                      className="navbar-link__inset-bg"
                      transition={
                        shouldReduceMotion
                          ? { duration: 0.1 }
                          : { type: 'spring', stiffness: 360, damping: 30 }
                      }
                    />
                  )}
                  <span className="navbar-link__label">{item.label}</span>
                </a>
              )
            })}
          </nav>

          <div className="navbar-actions">
            {isAuthenticated ? (
              <>
                <motion.button
                  type="button"
                  className="navbar-login-btn"
                  onClick={handleLogoutClick}
                  whileHover={shouldReduceMotion ? undefined : { y: -1 }}
                  whileTap={shouldReduceMotion ? undefined : { scale: 0.96, y: 1 }}
                >
                  <LogOut size={14} style={{ display: 'inline', marginRight: 6, verticalAlign: '-2px' }} aria-hidden="true" />
                  Logout
                </motion.button>

                <motion.span
                  className="navbar-cta-magnetic"
                  style={ctaMagnetic.style}
                  {...ctaMagnetic.handlers}
                >
                  <motion.button
                    type="button"
                    className="btn-bubble btn-bubble--navy navbar-cta"
                    onClick={handleGetStarted}
                    whileHover={shouldReduceMotion ? undefined : { scale: 1.03, y: -1 }}
                    whileTap={shouldReduceMotion ? undefined : { scale: 0.95, y: 1 }}
                  >
                    <span>Dashboard</span>
                    <span className="navbar-cta__icon" aria-hidden="true">
                      <LayoutDashboard size={15} />
                    </span>
                    <SparkleEffect bursts={bursts} />
                  </motion.button>
                </motion.span>
              </>
            ) : (
              <>
                <motion.button
                  type="button"
                  className="navbar-login-btn"
                  onClick={handleLoginClick}
                  whileHover={shouldReduceMotion ? undefined : { y: -1 }}
                  whileTap={shouldReduceMotion ? undefined : { scale: 0.96, y: 1 }}
                >
                  Login
                </motion.button>

                <motion.span
                  className="navbar-cta-magnetic"
                  style={ctaMagnetic.style}
                  {...ctaMagnetic.handlers}
                >
                  <motion.button
                    type="button"
                    className="btn-bubble btn-bubble--navy navbar-cta"
                    onClick={handleGetStarted}
                    whileHover={shouldReduceMotion ? undefined : { scale: 1.03, y: -1 }}
                    whileTap={shouldReduceMotion ? undefined : { scale: 0.95, y: 1 }}
                  >
                    <span>Get Started</span>
                    <span className="navbar-cta__icon" aria-hidden="true">
                      <ArrowRight size={15} />
                    </span>
                    <SparkleEffect bursts={bursts} />
                  </motion.button>
                </motion.span>
              </>
            )}
          </div>

          <motion.button
            type="button"
            className="navbar-menu-toggle"
            onClick={() => setMobileOpen((prev) => !prev)}
            aria-expanded={mobileOpen}
            aria-controls="mobile-nav-panel"
            aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
            whileTap={shouldReduceMotion ? undefined : { scale: 0.94 }}
          >
            {mobileOpen ? <X size={21} aria-hidden="true" /> : <Menu size={21} aria-hidden="true" />}
          </motion.button>
        </div>

        <AnimatePresence>
          {mobileOpen && (
            <motion.div
              id="mobile-nav-panel"
              className="navbar-mobile-panel"
              initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -10, scale: 0.98 }}
              animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
              exit={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: -8, scale: 0.98 }}
              transition={{ duration: 0.2, ease: 'easeOut' }}
            >
              <nav className="navbar-mobile-links" aria-label="Mobile navigation">
                {NAV_ITEMS.map((item) => {
                  const isActive = location.pathname === '/' && activeId === item.id
                  return (
                    <a
                      key={item.id}
                      href={`/#${item.id}`}
                      className={`navbar-mobile-link ${isActive ? 'navbar-mobile-link--active' : ''}`}
                      aria-current={isActive ? 'location' : undefined}
                      onClick={(e) => handleNavClick(e, item.id)}
                    >
                      {item.label}
                    </a>
                  )
                })}
              </nav>

              <div className="navbar-mobile-actions">
                {isAuthenticated ? (
                  <>
                    <button
                      type="button"
                      className="navbar-mobile-login-btn"
                      onClick={handleLogoutClick}
                    >
                      Logout
                    </button>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy navbar-mobile-cta"
                      onClick={handleGetStarted}
                    >
                      <span>Open Dashboard</span>
                      <LayoutDashboard size={16} aria-hidden="true" />
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      className="navbar-mobile-login-btn"
                      onClick={handleLoginClick}
                    >
                      Login
                    </button>
                    <button
                      type="button"
                      className="btn-bubble btn-bubble--navy navbar-mobile-cta"
                      onClick={handleGetStarted}
                    >
                      <span>Get Started</span>
                      <ArrowRight size={16} aria-hidden="true" />
                    </button>
                  </>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </header>
  )
}

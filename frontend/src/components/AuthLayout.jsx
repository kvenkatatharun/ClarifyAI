import { Link } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { ArrowLeft, Sparkles } from 'lucide-react'
import { BrandMark } from '../shared/BrandMark'
import './AuthLayout.css'

export function AuthLayout({
  eyebrow,
  title,
  subtitle,
  children,
  footerNote,
}) {
  const shouldReduceMotion = useReducedMotion()

  return (
    <div className="auth-page">
      <header className="auth-topbar">
        <div className="container auth-topbar__inner">
          <Link to="/" className="auth-topbar__brand" aria-label="ClarifyAI Home">
            <BrandMark size={36} />
          </Link>

          <Link to="/" className="auth-back-pill">
            <ArrowLeft size={16} aria-hidden="true" />
            <span>Back to Home</span>
          </Link>
        </div>
      </header>

      <main id="main-content" className="auth-main">
        <div className="container auth-container">
          <motion.section
            className="auth-card"
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 20, scale: 0.985 }}
            animate={shouldReduceMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
            transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
            aria-labelledby="auth-page-title"
          >
            <span className="auth-card__bubble auth-card__bubble--top" aria-hidden="true" />
            <span className="auth-card__bubble auth-card__bubble--bottom" aria-hidden="true" />

            <div className="auth-card__header">
              {eyebrow && (
                <span className="auth-eyebrow">
                  <span className="auth-eyebrow__icon" aria-hidden="true">
                    <Sparkles size={13} />
                  </span>
                  <span>{eyebrow}</span>
                </span>
              )}
              <h1 id="auth-page-title" className="auth-title">
                {title}
              </h1>
              {subtitle && <p className="auth-subtitle">{subtitle}</p>}
            </div>

            <div className="auth-card__body">{children}</div>

            {footerNote && <div className="auth-card__footer">{footerNote}</div>}
          </motion.section>
        </div>
      </main>
    </div>
  )
}

import { useLocation, useNavigate } from 'react-router-dom'
import { motion, useReducedMotion } from 'framer-motion'
import { BrandMark } from '../shared/BrandMark'
import { scrollToSection } from '../shared/scrollToSection'
import './Footer.css'

const FOOTER_LINKS = [
  { label: 'Home', id: 'home' },
  { label: 'How It Works', id: 'how-it-works' },
  { label: 'Technology', id: 'technology' },
  { label: 'Our Vision', id: 'vision' },
]

export function Footer() {
  const shouldReduceMotion = useReducedMotion()
  const location = useLocation()
  const navigate = useNavigate()

  const handleLinkClick = (event, sectionId) => {
    event.preventDefault()
    if (location.pathname === '/') {
      scrollToSection(sectionId, Boolean(shouldReduceMotion))
    } else {
      navigate(`/#${sectionId}`)
    }
  }

  return (
    <footer className="site-footer">
      <div className="container">
        <motion.div
          className="footer-surface"
          initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.25 }}
          transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
        >
          <div className="footer-brand">
            <a
              href="/#home"
              className="footer-brand-link"
              aria-label="ClarifyAI back to top"
              onClick={(e) => handleLinkClick(e, 'home')}
            >
              <BrandMark size={38} showTagline />
            </a>
            <p className="footer-about">
              An AI-powered requirement clarification platform turning vague client requests into
              clear, structured project specifications.
            </p>
          </div>

          <nav className="footer-nav" aria-label="Footer navigation">
            {FOOTER_LINKS.map((link) => (
              <a
                key={link.id}
                href={`/#${link.id}`}
                className="footer-link"
                onClick={(e) => handleLinkClick(e, link.id)}
              >
                {link.label}
              </a>
            ))}
          </nav>
        </motion.div>

        <div className="footer-bottom">
          <span>ClarifyAI — Think Clearly. Build Confidently.</span>
        </div>
      </div>
    </footer>
  )
}

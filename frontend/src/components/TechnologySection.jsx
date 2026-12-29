import { motion, useReducedMotion } from 'framer-motion'
import {
  Brain,
  CheckCircle2,
  Cpu,
  Languages,
  LineChart,
  Sparkles,
} from 'lucide-react'
import './TechnologySection.css'

const TECH_PILLARS = [
  {
    id: 'nlp',
    title: 'NLP',
    subtitle: 'Natural Language Processing',
    description: 'Understands natural human language and extracts requirements.',
    status: 'Planned',
    Icon: Languages,
    tone: 'navy',
  },
  {
    id: 'llm',
    title: 'LLM',
    subtitle: 'Large Language Models',
    description: 'Interprets context and helps generate clarification questions.',
    status: 'Planned',
    Icon: Sparkles,
    tone: 'orange',
  },
  {
    id: 'ai',
    title: 'AI',
    subtitle: 'Intelligent Coordination',
    description: 'Coordinates intelligent analysis and clarification.',
    status: 'Planned',
    Icon: Brain,
    tone: 'navy',
  },
  {
    id: 'ml',
    title: 'ML',
    subtitle: 'Machine Learning',
    description: 'Supports data-driven pattern detection and prediction.',
    status: 'Planned',
    Icon: LineChart,
    tone: 'orange',
  },
]

const CONVERGING_PATHS = [
  { d: 'M 125 0 C 125 54, 430 42, 482 94', color: '#173A68', delay: 0 },
  { d: 'M 375 0 C 375 46, 460 54, 494 94', color: '#B45F14', delay: 0.3 },
  { d: 'M 625 0 C 625 46, 540 54, 506 94', color: '#173A68', delay: 0.6 },
  { d: 'M 875 0 C 875 54, 570 42, 518 94', color: '#B45F14', delay: 0.9 },
]

export function TechnologySection() {
  const shouldReduceMotion = useReducedMotion()

  return (
    <section id="technology" className="section-block tech-section">
      <div className="container">
        <motion.div
          className="section-header"
          initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.3 }}
          transition={{ duration: 0.55, ease: [0.22, 1, 0.36, 1] }}
        >
          <span className="section-eyebrow">
            <span className="section-eyebrow__dot" aria-hidden="true" />
            Technology Architecture
          </span>
          <h2 className="section-title">The Intelligence Behind ClarifyAI</h2>
          <p className="section-subtitle">
            Four foundational intelligence layers designed to work together in a unified system.
          </p>
        </motion.div>

        {/* Four planned neumorphic technology cards */}
        <div className="tech-grid">
          {TECH_PILLARS.map((item, index) => {
            const IconComponent = item.Icon
            return (
              <motion.article
                key={item.id}
                className={`tech-card tech-card--${item.tone}`}
                initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 24 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={
                  shouldReduceMotion
                    ? { duration: 0.2 }
                    : { duration: 0.52, delay: index * 0.09, ease: [0.22, 1, 0.36, 1] }
                }
                whileHover={
                  shouldReduceMotion
                    ? undefined
                    : {
                        y: -7,
                        transition: { duration: 0.24, ease: 'easeOut' },
                      }
                }
              >
                <div className="tech-card__header">
                  <div className="tech-card__icon-well">
                    <div className={`tech-card__icon tech-card__icon--${item.tone}`}>
                      <IconComponent size={20} aria-hidden="true" />
                    </div>
                  </div>
                  <span className="tech-status-badge">{item.status}</span>
                </div>

                <h3 className="tech-card__title">{item.title}</h3>
                <p className="tech-card__subtitle">{item.subtitle}</p>
                <p className="tech-card__desc">{item.description}</p>
              </motion.article>
            )
          })}
        </div>

        {/* Desktop converging paths from all 4 cards to the central engine */}
        <div className="tech-converge-desktop" aria-hidden="true">
          <svg viewBox="0 0 1000 96" fill="none" preserveAspectRatio="none" className="tech-converge-svg">
            {CONVERGING_PATHS.map((path, idx) => (
              <g key={idx}>
                <path
                  d={path.d}
                  stroke={path.color}
                  strokeOpacity="0.16"
                  strokeWidth="4"
                  vectorEffect="non-scaling-stroke"
                />
                <motion.path
                  d={path.d}
                  className="tech-dash-flow"
                  stroke={path.color}
                  strokeOpacity="0.76"
                  strokeWidth="2.2"
                  strokeDasharray="6 6"
                  vectorEffect="non-scaling-stroke"
                  initial={shouldReduceMotion ? false : { pathLength: 0 }}
                  whileInView={{ pathLength: 1 }}
                  viewport={{ once: true, amount: 0.4 }}
                  transition={
                    shouldReduceMotion
                      ? { duration: 0.25 }
                      : { pathLength: { duration: 0.9, delay: idx * 0.08, ease: 'easeOut' } }
                  }
                />
                {!shouldReduceMotion && (
                  <circle r="3.6" fill="#F2A65A" stroke="#FFFFFF" strokeWidth="1.3">
                    <animateMotion
                      dur="2.4s"
                      begin={`${path.delay}s`}
                      repeatCount="indefinite"
                      path={path.d}
                    />
                  </circle>
                )}
              </g>
            ))}
          </svg>
        </div>

        {/* Mobile/tablet vertical convergence indicator */}
        <div className="tech-converge-mobile" aria-hidden="true">
          <span className="tech-converge-mobile__stem" />
        </div>

        {/* Central Engine Hub with subtle animated glow and gentle entrance pulse */}
        <motion.div
          className="tech-engine-wrap"
          initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.95, y: 18 }}
          whileInView={
            shouldReduceMotion
              ? { opacity: 1 }
              : {
                  opacity: 1,
                  scale: [0.96, 1.02, 1],
                  y: 0,
                }
          }
          viewport={{ once: true, amount: 0.3 }}
          transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
        >
          <div className="tech-engine-stage">
            {!shouldReduceMotion && (
              <motion.span
                className="tech-engine-aura"
                aria-hidden="true"
                animate={{ scale: [0.96, 1.07, 0.96], opacity: [0.45, 0.8, 0.45] }}
                transition={{ duration: 4.4, repeat: Infinity, ease: 'easeInOut' }}
              />
            )}

            <div className="tech-engine-hub">
              <motion.div
                className="tech-engine-hub__icon"
                animate={shouldReduceMotion ? undefined : { rotate: [0, 8, -8, 0] }}
                transition={
                  shouldReduceMotion
                    ? undefined
                    : { duration: 7, repeat: Infinity, ease: 'easeInOut' }
                }
              >
                <Cpu size={24} aria-hidden="true" />
              </motion.div>
              <div className="tech-engine-hub__body">
                <span className="tech-engine-hub__tag">Planned Core Architecture</span>
                <h3 className="tech-engine-hub__title">Intelligent Requirement Engine</h3>
              </div>
            </div>
          </div>

          <div className="tech-outcome-stem" aria-hidden="true">
            <span className="tech-outcome-stem__line" />
            <motion.span
              className="tech-outcome-stem__dot"
              animate={shouldReduceMotion ? undefined : { y: [-14, 14], opacity: [0.4, 1, 0.4] }}
              transition={
                shouldReduceMotion
                  ? undefined
                  : { duration: 1.8, repeat: Infinity, ease: 'easeInOut' }
              }
            />
          </div>

          <motion.div
            className="tech-outcome-banner"
            whileHover={shouldReduceMotion ? undefined : { y: -3 }}
          >
            <span className="tech-outcome-banner__icon" aria-hidden="true">
              <CheckCircle2 size={22} />
            </span>
            <p className="tech-outcome-banner__text">
              Clear, Structured and Actionable Project Specifications.
            </p>
          </motion.div>
        </motion.div>
      </div>
    </section>
  )
}

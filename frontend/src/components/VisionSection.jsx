import { motion, useReducedMotion } from 'framer-motion'
import { Compass } from 'lucide-react'
import './VisionSection.css'

export function VisionSection() {
  const shouldReduceMotion = useReducedMotion()

  return (
    <section id="vision" className="section-block vision-section">
      <div className="container">
        <div className="vision-neu-frame">
          <motion.div
            className="vision-card"
            initial={shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 24 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.3 }}
            transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
          >
            {/* Decorative floating bubbles inside navy card */}
            <span className="vision-card__glow vision-card__glow--orange" aria-hidden="true" />
            <span className="vision-card__glow vision-card__glow--blue" aria-hidden="true" />
            <motion.span
              className="vision-card__bubble vision-card__bubble--lg"
              aria-hidden="true"
              animate={shouldReduceMotion ? undefined : { y: [0, -8, 0] }}
              transition={
                shouldReduceMotion
                  ? undefined
                  : { duration: 6.5, repeat: Infinity, ease: 'easeInOut' }
              }
            />
            <motion.span
              className="vision-card__bubble vision-card__bubble--sm"
              aria-hidden="true"
              animate={shouldReduceMotion ? undefined : { y: [0, 7, 0] }}
              transition={
                shouldReduceMotion
                  ? undefined
                  : { duration: 5.5, repeat: Infinity, ease: 'easeInOut' }
              }
            />

            <div className="vision-card__content">
              <div className="vision-eyebrow">
                <span className="vision-eyebrow__icon" aria-hidden="true">
                  <Compass size={15} />
                </span>
                <span>Shared Understanding</span>
              </div>

              <h2 className="vision-heading">Our Vision</h2>

              <p className="vision-statement">
                To transform the way clients and developers communicate by creating an intelligent
                system that understands human language, identifies uncertainty, and converts
                incomplete ideas into precise and actionable project requirements.
              </p>

              <div className="vision-highlight-row">
                <span className="vision-highlight-pill">
                  <span className="vision-highlight-pill__dot" aria-hidden="true" />
                  Think Clearly. Build Confidently.
                </span>
              </div>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  )
}

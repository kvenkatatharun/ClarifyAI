import { useEffect, useState } from 'react'
import { motion, useMotionValue, useReducedMotion } from 'framer-motion'
import { ArrowDownRight, Compass } from 'lucide-react'
import { scrollToSection } from '../shared/scrollToSection'
import { useMagneticHover } from '../shared/useMagneticHover'
import { useSparkleBursts } from '../shared/useSparkleBursts'
import { BubbleOrb } from './BubbleOrb'
import { SparkleEffect } from './SparkleEffect'
import './HeroSection.css'

export function HeroSection() {
  const shouldReduceMotion = useReducedMotion()
  const [allowParallax, setAllowParallax] = useState(false)
  const pointerX = useMotionValue(0)
  const pointerY = useMotionValue(0)

  const exploreBursts = useSparkleBursts()
  const workflowBursts = useSparkleBursts()
  const exploreMagnetic = useMagneticHover(6)
  const workflowMagnetic = useMagneticHover(5)

  useEffect(() => {
    const media = window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 1024px)')
    const sync = () => setAllowParallax(media.matches && !shouldReduceMotion)
    sync()
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [shouldReduceMotion])

  const handlePointerMove = (event) => {
    if (!allowParallax) return
    const rect = event.currentTarget.getBoundingClientRect()
    if (rect.width === 0 || rect.height === 0) return
    const nx = ((event.clientX - rect.left) / rect.width) * 2 - 1
    const ny = ((event.clientY - rect.top) / rect.height) * 2 - 1
    pointerX.set(Math.max(-1, Math.min(1, nx)))
    pointerY.set(Math.max(-1, Math.min(1, ny)))
  }

  const handlePointerLeave = () => {
    pointerX.set(0)
    pointerY.set(0)
  }

  const handleExploreClick = (event) => {
    exploreBursts.triggerBurst(event)
    scrollToSection('technology', Boolean(shouldReduceMotion))
  }

  const handleWorkflowClick = (event) => {
    workflowBursts.triggerBurst(event)
    scrollToSection('how-it-works', Boolean(shouldReduceMotion))
  }

  const containerVariants = {
    hidden: { opacity: 0 },
    visible: {
      opacity: 1,
      transition: {
        staggerChildren: shouldReduceMotion ? 0 : 0.1,
      },
    },
  }

  const itemVariants = {
    hidden: shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 20 },
    visible: shouldReduceMotion
      ? { opacity: 1, transition: { duration: 0.2 } }
      : {
          opacity: 1,
          y: 0,
          transition: { duration: 0.65, ease: [0.22, 1, 0.36, 1] },
        },
  }

  return (
    <section
      id="home"
      className="hero-section"
      onPointerMove={handlePointerMove}
      onPointerLeave={handlePointerLeave}
    >
      <div className="container hero-grid">
        <motion.div
          className="hero-content"
          variants={containerVariants}
          initial="hidden"
          animate="visible"
        >
          <motion.div variants={itemVariants} className="hero-badge">
            <span className="hero-badge__star" aria-hidden="true">
              ✦
            </span>
            <span>AI-POWERED REQUIREMENT INTELLIGENCE</span>
          </motion.div>

          <motion.h1 variants={itemVariants} className="hero-heading">
            Turn Vague Ideas Into{' '}
            <span className="hero-heading__gradient">Clear Project Requirements</span>.
          </motion.h1>

          <motion.p variants={itemVariants} className="hero-description">
            Stop guessing what your clients really need. ClarifyAI intelligently analyzes project
            requests, identifies missing information, and transforms unclear ideas into actionable
            project briefs.
          </motion.p>

          <motion.div variants={itemVariants} className="hero-actions">
            <motion.span
              className="hero-btn-magnetic"
              style={exploreMagnetic.style}
              {...exploreMagnetic.handlers}
            >
              <motion.button
                type="button"
                className="btn-bubble btn-bubble--navy hero-btn"
                onClick={handleExploreClick}
                whileHover={shouldReduceMotion ? undefined : { scale: 1.03, y: -2 }}
                whileTap={shouldReduceMotion ? undefined : { scale: 0.95, y: 1 }}
              >
                <span className="hero-btn__icon-circle hero-btn__icon-circle--navy" aria-hidden="true">
                  <Compass size={17} />
                </span>
                <span>Explore ClarifyAI</span>
                <SparkleEffect bursts={exploreBursts.bursts} />
              </motion.button>
            </motion.span>

            <motion.span
              className="hero-btn-magnetic"
              style={workflowMagnetic.style}
              {...workflowMagnetic.handlers}
            >
              <motion.button
                type="button"
                className="btn-bubble btn-bubble--outline hero-btn"
                onClick={handleWorkflowClick}
                whileHover={shouldReduceMotion ? undefined : { scale: 1.03, y: -2 }}
                whileTap={shouldReduceMotion ? undefined : { scale: 0.95, y: 1 }}
              >
                <span>See How It Works</span>
                <span className="hero-btn__icon-circle hero-btn__icon-circle--light" aria-hidden="true">
                  <ArrowDownRight size={16} />
                </span>
                <SparkleEffect bursts={workflowBursts.bursts} />
              </motion.button>
            </motion.span>
          </motion.div>

          <motion.div variants={itemVariants} className="hero-tagline-chip">
            <span className="hero-tagline-chip__dot" aria-hidden="true" />
            <span>Think Clearly. Build Confidently.</span>
          </motion.div>
        </motion.div>

        <div className="hero-visual">
          <BubbleOrb pointerX={pointerX} pointerY={pointerY} />
        </div>
      </div>
    </section>
  )
}

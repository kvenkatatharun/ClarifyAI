import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { useReducedMotion } from 'framer-motion'
import { Footer } from '../components/Footer'
import { HeroSection } from '../components/HeroSection'
import { Navbar } from '../components/Navbar'
import { TechnologySection } from '../components/TechnologySection'
import { VisionSection } from '../components/VisionSection'
import { WorkflowSection } from '../components/WorkflowSection'
import { scrollToSection } from '../shared/scrollToSection'

export function HomePage() {
  const location = useLocation()
  const shouldReduceMotion = useReducedMotion()

  useEffect(() => {
    if (!location.hash) return
    const targetId = location.hash.replace(/^#/, '')
    const timerId = window.setTimeout(() => {
      scrollToSection(targetId, Boolean(shouldReduceMotion))
    }, 60)
    return () => window.clearTimeout(timerId)
  }, [location.hash, shouldReduceMotion])

  return (
    <>
      <Navbar />
      <main id="main-content" className="app-main">
        <HeroSection />
        <WorkflowSection />
        <TechnologySection />
        <VisionSection />
      </main>
      <Footer />
    </>
  )
}

import { useCallback, useEffect, useState } from 'react'
import { useMotionValue, useReducedMotion, useSpring } from 'framer-motion'

export function useMagneticHover(strength = 6) {
  const shouldReduceMotion = useReducedMotion()
  const [enabled, setEnabled] = useState(false)

  const rawX = useMotionValue(0)
  const rawY = useMotionValue(0)
  const x = useSpring(rawX, { stiffness: 260, damping: 20, mass: 0.45 })
  const y = useSpring(rawY, { stiffness: 260, damping: 20, mass: 0.45 })

  useEffect(() => {
    const media = window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 1024px)')
    const sync = () => setEnabled(media.matches && !shouldReduceMotion)
    sync()
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [shouldReduceMotion])

  const onMouseMove = useCallback(
    (event) => {
      if (!enabled) return
      const rect = event.currentTarget.getBoundingClientRect()
      if (!rect.width || !rect.height) return
      const offsetX = ((event.clientX - rect.left) / rect.width - 0.5) * 2
      const offsetY = ((event.clientY - rect.top) / rect.height - 0.5) * 2
      rawX.set(offsetX * strength)
      rawY.set(offsetY * strength)
    },
    [enabled, rawX, rawY, strength],
  )

  const onMouseLeave = useCallback(() => {
    rawX.set(0)
    rawY.set(0)
  }, [rawX, rawY])

  return {
    style: enabled ? { x, y } : undefined,
    handlers: enabled ? { onMouseMove, onMouseLeave } : {},
  }
}

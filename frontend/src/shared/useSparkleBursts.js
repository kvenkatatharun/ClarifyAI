import { useCallback, useEffect, useRef, useState } from 'react'

export function useSparkleBursts() {
  const [bursts, setBursts] = useState([])
  const timeoutsRef = useRef([])
  const nextIdRef = useRef(1)

  useEffect(() => {
    const timers = timeoutsRef.current
    return () => {
      timers.forEach((timerId) => window.clearTimeout(timerId))
    }
  }, [])

  const triggerBurst = useCallback((event) => {
    const target = event?.currentTarget
    let x = 50
    let y = 50

    if (target) {
      const rect = target.getBoundingClientRect()
      const hasPointerCoords =
        typeof event.clientX === 'number' &&
        typeof event.clientY === 'number' &&
        (event.clientX !== 0 || event.clientY !== 0)

      if (hasPointerCoords && rect.width > 0 && rect.height > 0) {
        x = ((event.clientX - rect.left) / rect.width) * 100
        y = ((event.clientY - rect.top) / rect.height) * 100
      }
    }

    const id = nextIdRef.current++
    setBursts((prev) => [...prev.slice(-3), { id, x, y }])

    const timerId = window.setTimeout(() => {
      setBursts((prev) => prev.filter((item) => item.id !== id))
    }, 720)

    timeoutsRef.current.push(timerId)
  }, [])

  return { bursts, triggerBurst }
}

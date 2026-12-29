import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import './SparkleEffect.css'

const SPARKLE_PARTICLES = [
  { angle: -145, distance: 34, size: 12, color: '#F2A65A', type: 'star', delay: 0 },
  { angle: -88, distance: 40, size: 10, color: '#FFFFFF', type: 'star', delay: 0.02 },
  { angle: -32, distance: 36, size: 13, color: '#F2A65A', type: 'star', delay: 0.03 },
  { angle: 24, distance: 38, size: 8, color: '#EDF3FC', type: 'dot', delay: 0.01 },
  { angle: 88, distance: 34, size: 11, color: '#F2A65A', type: 'star', delay: 0.04 },
  { angle: 146, distance: 36, size: 7, color: '#BFD8FA', type: 'dot', delay: 0.02 },
  { angle: 196, distance: 30, size: 9, color: '#FFFFFF', type: 'dot', delay: 0.05 },
]

function getOffset(angleDeg, distance) {
  const rad = (angleDeg * Math.PI) / 180
  return {
    x: Math.cos(rad) * distance,
    y: Math.sin(rad) * distance,
  }
}

export function SparkleEffect({ bursts = [] }) {
  const shouldReduceMotion = useReducedMotion()

  if (shouldReduceMotion || bursts.length === 0) {
    return null
  }

  return (
    <span className="sparkle-effect-layer" aria-hidden="true">
      <AnimatePresence>
        {bursts.map((burst) => (
          <span
            key={burst.id}
            className="sparkle-burst-origin"
            style={{ left: `${burst.x}%`, top: `${burst.y}%` }}
          >
            <motion.span
              className="sparkle-burst-ring"
              initial={{ scale: 0.3, opacity: 0.7 }}
              animate={{ scale: 1.75, opacity: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.52, ease: 'easeOut' }}
            />
            {SPARKLE_PARTICLES.map((particle, idx) => {
              const { x, y } = getOffset(particle.angle, particle.distance)
              return (
                <motion.span
                  key={`${burst.id}-${idx}`}
                  className="sparkle-particle"
                  initial={{ x: 0, y: 0, scale: 0.2, opacity: 1, rotate: 0 }}
                  animate={{
                    x,
                    y,
                    scale: [0.3, 1.15, 0],
                    opacity: [0, 1, 0],
                    rotate: particle.type === 'star' ? 90 : 0,
                  }}
                  transition={{
                    duration: 0.62,
                    delay: particle.delay,
                    ease: [0.22, 1, 0.36, 1],
                  }}
                >
                  {particle.type === 'star' ? (
                    <svg
                      width={particle.size}
                      height={particle.size}
                      viewBox="0 0 16 16"
                      fill="none"
                    >
                      <path
                        d="M8 0.5C8.6 5.2 10.8 7.4 15.5 8C10.8 8.6 8.6 10.8 8 15.5C7.4 10.8 5.2 8.6 0.5 8C5.2 7.4 7.4 5.2 8 0.5Z"
                        fill={particle.color}
                      />
                    </svg>
                  ) : (
                    <span
                      className="sparkle-dot"
                      style={{
                        width: particle.size,
                        height: particle.size,
                        backgroundColor: particle.color,
                      }}
                    />
                  )}
                </motion.span>
              )
            })}
          </span>
        ))}
      </AnimatePresence>
    </span>
  )
}

import { motion, useReducedMotion, useSpring, useTransform } from 'framer-motion'
import { FileCheck2, HelpCircle, Sparkles } from 'lucide-react'
import './BubbleOrb.css'

const GLASS_NODES = [
  {
    id: 'ai-analysis',
    label: 'AI Analysis',
    Icon: Sparkles,
    accent: 'navy',
    positionClass: 'orb-glass-node--top',
    path: 'M 392 260 C 318 175, 266 108, 186 106',
    floatOffset: -7,
    delay: 0.2,
    dotDur: '3.2s',
  },
  {
    id: 'smart-questions',
    label: 'Smart Questions',
    Icon: HelpCircle,
    accent: 'orange',
    positionClass: 'orb-glass-node--mid',
    path: 'M 392 260 C 314 234, 246 274, 174 260',
    floatOffset: 7,
    delay: 0.35,
    dotDur: '2.9s',
  },
  {
    id: 'clear-brief',
    label: 'Clear Brief',
    Icon: FileCheck2,
    accent: 'navy',
    positionClass: 'orb-glass-node--bottom',
    path: 'M 392 260 C 322 350, 268 416, 194 416',
    floatOffset: -6,
    delay: 0.5,
    dotDur: '3.4s',
  },
]

const FLOATING_BUBBLES = [
  { className: 'orb-mini-bubble orb-mini-bubble--1', dy: -11, dx: 4, duration: 5.4, mobileHidden: false },
  { className: 'orb-mini-bubble orb-mini-bubble--2', dy: 10, dx: -4, duration: 6.2, mobileHidden: false },
  { className: 'orb-mini-bubble orb-mini-bubble--3', dy: -9, dx: 5, duration: 4.8, mobileHidden: true },
  { className: 'orb-mini-bubble orb-mini-bubble--4', dy: 11, dx: -5, duration: 6.6, mobileHidden: true },
  { className: 'orb-mini-bubble orb-mini-bubble--5', dy: -8, dx: 3, duration: 5.8, mobileHidden: false },
  { className: 'orb-mini-bubble orb-mini-bubble--6', dy: 9, dx: -3, duration: 7.0, mobileHidden: true },
]

const TINY_SPARKLES = [
  { className: 'orb-sparkle orb-sparkle--1', color: '#F2A65A', size: 15, delay: 0, mobileHidden: false },
  { className: 'orb-sparkle orb-sparkle--2', color: '#173A68', size: 12, delay: 0.9, mobileHidden: false },
  { className: 'orb-sparkle orb-sparkle--3', color: '#FFFFFF', size: 14, delay: 1.5, mobileHidden: true },
  { className: 'orb-sparkle orb-sparkle--4', color: '#F2A65A', size: 11, delay: 0.4, mobileHidden: true },
  { className: 'orb-sparkle orb-sparkle--5', color: '#27538E', size: 13, delay: 1.9, mobileHidden: true },
]

export function BubbleOrb({ pointerX, pointerY }) {
  const shouldReduceMotion = useReducedMotion()

  const smoothX = useSpring(pointerX, { stiffness: 90, damping: 20, mass: 0.6 })
  const smoothY = useSpring(pointerY, { stiffness: 90, damping: 20, mass: 0.6 })

  const orbShiftX = useTransform(smoothX, [-1, 1], [-14, 14])
  const orbShiftY = useTransform(smoothY, [-1, 1], [-12, 12])
  const orbTiltY = useTransform(smoothX, [-1, 1], [-7, 7])
  const orbTiltX = useTransform(smoothY, [-1, 1], [7, -7])
  const nodeShiftX = useTransform(smoothX, [-1, 1], [11, -11])
  const nodeShiftY = useTransform(smoothY, [-1, 1], [9, -9])
  const haloShiftX = useTransform(smoothX, [-1, 1], [-22, 22])
  const haloShiftY = useTransform(smoothY, [-1, 1], [-18, 18])

  return (
    <div className="orb-stage" aria-hidden="true">
      {/* Ambient layered halo */}
      <motion.div
        className="orb-halo"
        style={shouldReduceMotion ? undefined : { x: haloShiftX, y: haloShiftY }}
      />

      {/* Delicate glowing curved connector lines + traveling luminous dots */}
      <svg
        className="orb-connectors-svg"
        viewBox="0 0 600 520"
        fill="none"
        preserveAspectRatio="xMidYMid meet"
      >
        <defs>
          <linearGradient id="orb-line-grad-navy" x1="170" y1="100" x2="392" y2="260" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#173A68" stopOpacity="0.86" />
            <stop offset="55%" stopColor="#5D8ED6" stopOpacity="0.78" />
            <stop offset="100%" stopColor="#F2A65A" stopOpacity="0.95" />
          </linearGradient>
          <linearGradient id="orb-line-grad-orange" x1="170" y1="260" x2="392" y2="260" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#B45F14" stopOpacity="0.88" />
            <stop offset="50%" stopColor="#F2A65A" stopOpacity="0.98" />
            <stop offset="100%" stopColor="#EDF3FC" stopOpacity="0.95" />
          </linearGradient>
          <filter id="orb-line-glow" x="-15%" y="-15%" width="130%" height="130%">
            <feGaussianBlur stdDeviation="3.4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {GLASS_NODES.map((node, index) => (
          <g key={node.id}>
            <motion.path
              d={node.path}
              stroke={node.accent === 'orange' ? 'url(#orb-line-grad-orange)' : 'url(#orb-line-grad-navy)'}
              strokeWidth="4.5"
              strokeLinecap="round"
              opacity="0.24"
              filter="url(#orb-line-glow)"
              initial={shouldReduceMotion ? false : { pathLength: 0, opacity: 0 }}
              animate={{ pathLength: 1, opacity: 0.24 }}
              transition={{ duration: 0.9, delay: 0.2 + index * 0.14, ease: 'easeOut' }}
            />
            <motion.path
              d={node.path}
              className="orb-connector-dash"
              stroke={node.accent === 'orange' ? 'url(#orb-line-grad-orange)' : 'url(#orb-line-grad-navy)'}
              strokeWidth="2"
              strokeLinecap="round"
              strokeDasharray="6 6"
              initial={shouldReduceMotion ? false : { pathLength: 0, opacity: 0 }}
              animate={{ pathLength: 1, opacity: 0.92 }}
              transition={
                shouldReduceMotion
                  ? { duration: 0.3 }
                  : {
                      pathLength: { duration: 0.85, delay: 0.2 + index * 0.14, ease: 'easeOut' },
                      opacity: { duration: 0.5, delay: 0.2 + index * 0.14 },
                    }
              }
            />
            {!shouldReduceMotion && (
              <circle
                r="4"
                fill={node.accent === 'orange' ? '#F2A65A' : '#FFFFFF'}
                stroke={node.accent === 'orange' ? '#FFFFFF' : '#173A68'}
                strokeWidth="1.5"
                filter="url(#orb-line-glow)"
              >
                <animateMotion dur={node.dotDur} repeatCount="indefinite" path={node.path} />
              </circle>
            )}
            <circle
              cx="392"
              cy="260"
              r="5.5"
              fill="#FFFFFF"
              stroke="#F2A65A"
              strokeWidth="2"
              opacity="0.92"
            />
          </g>
        ))}
      </svg>

      {/* Main 3D layered semi-circle / orb extending partly past the right edge */}
      <motion.div
        className="orb-sphere-wrap"
        style={
          shouldReduceMotion
            ? undefined
            : {
                x: orbShiftX,
                y: orbShiftY,
                rotateX: orbTiltX,
                rotateY: orbTiltY,
                transformPerspective: 950,
              }
        }
        initial={shouldReduceMotion ? false : { opacity: 0, scale: 0.9 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.85, ease: [0.22, 1, 0.36, 1] }}
      >
        {/* Layered semi-transparent circular shapes */}
        <motion.div
          className="orb-glass-disc orb-glass-disc--outer"
          animate={shouldReduceMotion ? undefined : { rotate: 360, scale: [1, 1.03, 1] }}
          transition={
            shouldReduceMotion
              ? undefined
              : {
                  rotate: { duration: 42, repeat: Infinity, ease: 'linear' },
                  scale: { duration: 8, repeat: Infinity, ease: 'easeInOut' },
                }
          }
        />
        <motion.div
          className="orb-glass-disc orb-glass-disc--mid"
          animate={shouldReduceMotion ? undefined : { rotate: -360 }}
          transition={
            shouldReduceMotion
              ? undefined
              : { duration: 30, repeat: Infinity, ease: 'linear' }
          }
        />

        {/* Orbiting small satellite bubbles around the main orb */}
        <motion.div
          className="orb-satellite-orbit"
          animate={shouldReduceMotion ? undefined : { rotate: 360 }}
          transition={
            shouldReduceMotion
              ? undefined
              : { duration: 24, repeat: Infinity, ease: 'linear' }
          }
        >
          <span className="orb-satellite orb-satellite--orange" />
          <span className="orb-satellite orb-satellite--blue" />
          <span className="orb-satellite orb-satellite--white orb-hide-mobile" />
        </motion.div>

        {/* Outer rotating glass orbital ring */}
        <motion.div
          className="orb-outer-ring"
          animate={shouldReduceMotion ? undefined : { rotate: 360 }}
          transition={shouldReduceMotion ? undefined : { duration: 34, repeat: Infinity, ease: 'linear' }}
        >
          <span className="orb-outer-ring__node orb-outer-ring__node--top" />
          <span className="orb-outer-ring__node orb-outer-ring__node--bottom" />
        </motion.div>

        {/* Secondary counter-rotating dashed ring */}
        <motion.div
          className="orb-inner-orbit"
          animate={shouldReduceMotion ? undefined : { rotate: -360 }}
          transition={shouldReduceMotion ? undefined : { duration: 26, repeat: Infinity, ease: 'linear' }}
        />

        {/* Core 3D Sphere with soft reflections and subtle 3D float */}
        <motion.div
          className="orb-sphere"
          animate={
            shouldReduceMotion
              ? undefined
              : {
                  y: [-6, 6, -6],
                  rotateZ: [-1.5, 1.5, -1.5],
                  scale: [1, 1.015, 1],
                }
          }
          transition={
            shouldReduceMotion
              ? undefined
              : {
                  duration: 7,
                  repeat: Infinity,
                  ease: 'easeInOut',
                }
          }
        >
          <span className="orb-sphere__rim" />
          <motion.span
            className="orb-sphere__warm-glow"
            animate={
              shouldReduceMotion
                ? undefined
                : { opacity: [0.75, 1, 0.75], scale: [0.96, 1.08, 0.96] }
            }
            transition={
              shouldReduceMotion
                ? undefined
                : { duration: 5.5, repeat: Infinity, ease: 'easeInOut' }
            }
          />
          <span className="orb-sphere__cool-glow" />
          <span className="orb-sphere__specular" />
          <span className="orb-sphere__caustic" />

          {/* Glowing AI symbol in the center with animated glowing ring */}
          <motion.div
            className="orb-ai-core"
            animate={
              shouldReduceMotion
                ? undefined
                : {
                    scale: [1, 1.05, 1],
                  }
            }
            transition={
              shouldReduceMotion
                ? undefined
                : {
                    duration: 3.6,
                    repeat: Infinity,
                    ease: 'easeInOut',
                  }
            }
          >
            <span className="orb-ai-core__aura" />
            <motion.span
              className="orb-ai-core__ring"
              animate={shouldReduceMotion ? undefined : { rotate: 360 }}
              transition={
                shouldReduceMotion
                  ? undefined
                  : { duration: 9, repeat: Infinity, ease: 'linear' }
              }
            />
            <svg className="orb-ai-core__svg" viewBox="0 0 110 110" fill="none">
              <defs>
                <linearGradient id="orb-star-fill" x1="20" y1="16" x2="90" y2="94" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#FFFFFF" />
                  <stop offset="60%" stopColor="#EDF3FC" />
                  <stop offset="100%" stopColor="#F2A65A" />
                </linearGradient>
              </defs>
              <circle
                cx="55"
                cy="55"
                r="42"
                stroke="#FFFFFF"
                strokeOpacity="0.38"
                strokeWidth="1.2"
                strokeDasharray="4 5"
              />
              <circle cx="55" cy="55" r="30" stroke="#F2A65A" strokeOpacity="0.62" strokeWidth="1.3" />
              <path
                d="M55 18C57.6 39.2 70.8 52.4 92 55C70.8 57.6 57.6 70.8 55 92C52.4 70.8 39.2 57.6 18 55C39.2 52.4 52.4 39.2 55 18Z"
                fill="url(#orb-star-fill)"
              />
              <circle cx="80" cy="30" r="4" fill="#F2A65A" />
              <circle cx="31" cy="79" r="2.6" fill="#FFFFFF" fillOpacity="0.88" />
            </svg>
          </motion.div>
        </motion.div>
      </motion.div>

      {/* Three floating neumorphic + glass bubbles joined to the center */}
      <motion.div
        className="orb-glass-layer"
        style={shouldReduceMotion ? undefined : { x: nodeShiftX, y: nodeShiftY }}
      >
        {GLASS_NODES.map((node) => {
          const IconComponent = node.Icon
          return (
            <motion.div
              key={node.id}
              className={`orb-glass-node ${node.positionClass} orb-glass-node--${node.accent}`}
              initial={shouldReduceMotion ? false : { opacity: 0, x: -12, scale: 0.94 }}
              animate={
                shouldReduceMotion
                  ? { opacity: 1, x: 0, scale: 1 }
                  : {
                      opacity: 1,
                      x: 0,
                      scale: 1,
                      y: [0, node.floatOffset, 0],
                    }
              }
              whileHover={shouldReduceMotion ? undefined : { scale: 1.05, y: -3 }}
              transition={
                shouldReduceMotion
                  ? { duration: 0.25 }
                  : {
                      opacity: { duration: 0.55, delay: node.delay },
                      x: { duration: 0.55, delay: node.delay },
                      scale: { duration: 0.55, delay: node.delay },
                      y: {
                        duration: 4.4 + node.delay * 2.2,
                        repeat: Infinity,
                        ease: 'easeInOut',
                        delay: node.delay,
                      },
                    }
              }
            >
              <span className="orb-glass-node__icon">
                <IconComponent size={16} aria-hidden="true" />
              </span>
              <span className="orb-glass-node__label">{node.label}</span>
              <span className="orb-glass-node__pulse" />
            </motion.div>
          )
        })}
      </motion.div>

      {/* Floating small bubbles */}
      {FLOATING_BUBBLES.map((bubble, idx) => (
        <motion.span
          key={idx}
          className={`${bubble.className} ${bubble.mobileHidden ? 'orb-hide-mobile' : ''}`}
          animate={
            shouldReduceMotion
              ? undefined
              : {
                  y: [0, bubble.dy, 0],
                  x: [0, bubble.dx, 0],
                  scale: [1, 1.07, 1],
                }
          }
          transition={
            shouldReduceMotion
              ? undefined
              : {
                  duration: bubble.duration,
                  repeat: Infinity,
                  ease: 'easeInOut',
                }
          }
        />
      ))}

      {/* Tiny twinkling sparkles */}
      {TINY_SPARKLES.map((sparkle, idx) => (
        <motion.span
          key={idx}
          className={`${sparkle.className} ${sparkle.mobileHidden ? 'orb-hide-mobile' : ''}`}
          animate={
            shouldReduceMotion
              ? undefined
              : {
                  scale: [0.82, 1.24, 0.82],
                  opacity: [0.45, 1, 0.45],
                  rotate: [0, 22, 0],
                }
          }
          transition={
            shouldReduceMotion
              ? undefined
              : {
                  duration: 3.2,
                  delay: sparkle.delay,
                  repeat: Infinity,
                  ease: 'easeInOut',
                }
          }
        >
          <svg width={sparkle.size} height={sparkle.size} viewBox="0 0 16 16" fill="none">
            <path
              d="M8 0.5C8.6 5.2 10.8 7.4 15.5 8C10.8 8.6 8.6 10.8 8 15.5C7.4 10.8 5.2 8.6 0.5 8C5.2 7.4 7.4 5.2 8 0.5Z"
              fill={sparkle.color}
            />
          </svg>
        </motion.span>
      ))}
    </div>
  )
}

import { useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  ArrowDown,
  ArrowRight,
  BrainCircuit,
  FileCheck2,
  FileText,
  MessagesSquare,
  RefreshCw,
  ScanSearch,
} from 'lucide-react'
import './WorkflowSection.css'

const WORKFLOW_STEPS = [
  {
    number: '01',
    title: 'Project Request Input',
    description: "Enter the client's original project request.",
    Icon: FileText,
    tone: 'navy',
    isLoopTarget: false,
    isLoopSource: false,
  },
  {
    number: '02',
    title: 'AI Requirement Analysis',
    description: 'Understand and extract requirements using language intelligence.',
    Icon: BrainCircuit,
    tone: 'orange',
    isLoopTarget: true,
    isLoopSource: false,
  },
  {
    number: '03',
    title: 'Ambiguity & Missing Information Detection',
    description: 'Identify incomplete, unclear and conflicting details.',
    Icon: ScanSearch,
    tone: 'navy',
    isLoopTarget: false,
    isLoopSource: false,
  },
  {
    number: '04',
    title: 'Client Clarification System',
    description: 'Generate questions, collect answers and accept supporting documents.',
    Icon: MessagesSquare,
    tone: 'orange',
    isLoopTarget: false,
    isLoopSource: true,
  },
  {
    number: '05',
    title: 'Final Project Brief Generator',
    description: 'Produce a clear, structured project specification.',
    Icon: FileCheck2,
    tone: 'navy',
    isLoopTarget: false,
    isLoopSource: false,
  },
]

const FEEDBACK_ARC_PATH = 'M 700 4 C 700 72, 622 82, 500 82 C 378 82, 300 72, 300 12'

export function WorkflowSection() {
  const shouldReduceMotion = useReducedMotion()
  const [hoveredIndex, setHoveredIndex] = useState(null)

  const loopHighlighted = hoveredIndex === 1 || hoveredIndex === 3

  const cardVariants = {
    hidden: shouldReduceMotion ? { opacity: 0 } : { opacity: 0, y: 24 },
    visible: (index) =>
      shouldReduceMotion
        ? { opacity: 1, transition: { duration: 0.2 } }
        : {
            opacity: 1,
            y: 0,
            transition: {
              duration: 0.55,
              delay: index * 0.09,
              ease: [0.22, 1, 0.36, 1],
            },
          },
  }

  return (
    <section id="how-it-works" className="section-block workflow-section">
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
            How It Works
          </span>
          <h2 className="section-title">From Unclear Requests to Complete Clarity</h2>
          <p className="section-subtitle">
            An intelligent process that connects client ideas with developer understanding.
          </p>
        </motion.div>

        <div className="workflow-board">
          <div className="workflow-grid">
            {WORKFLOW_STEPS.map((step, index) => {
              const IconComponent = step.Icon
              const hasNext = index < WORKFLOW_STEPS.length - 1
              const isHighlighted =
                hoveredIndex === index ||
                (loopHighlighted && (step.isLoopTarget || step.isLoopSource))

              return (
                <div
                  key={step.number}
                  className={`workflow-slot ${
                    step.isLoopTarget ? 'workflow-slot--loop-target' : ''
                  } ${step.isLoopSource ? 'workflow-slot--loop-source' : ''}`}
                >
                  <motion.article
                    custom={index}
                    variants={cardVariants}
                    initial="hidden"
                    whileInView="visible"
                    viewport={{ once: true, amount: 0.18 }}
                    whileHover={
                      shouldReduceMotion
                        ? undefined
                        : {
                            y: -7,
                            transition: { duration: 0.24, ease: 'easeOut' },
                          }
                    }
                    onMouseEnter={() => setHoveredIndex(index)}
                    onMouseLeave={() => setHoveredIndex(null)}
                    className={`workflow-card workflow-card--${step.tone} ${
                      isHighlighted ? 'workflow-card--active' : ''
                    }`}
                  >
                    <div className="workflow-card__top">
                      <span className="workflow-card__step-pill">{step.number}</span>
                      {step.isLoopTarget && (
                        <span className="workflow-card__loop-tag">Refined by responses</span>
                      )}
                      {step.isLoopSource && (
                        <span className="workflow-card__loop-tag workflow-card__loop-tag--source">
                          Feeds Step 02
                        </span>
                      )}
                    </div>

                    <div className="workflow-card__icon-well">
                      <motion.div
                        className={`workflow-card__bubble workflow-card__bubble--${step.tone}`}
                        animate={
                          shouldReduceMotion
                            ? undefined
                            : { y: [0, -2.5, 0] }
                        }
                        transition={
                          shouldReduceMotion
                            ? undefined
                            : {
                                duration: 3.4,
                                delay: index * 0.35,
                                repeat: Infinity,
                                ease: 'easeInOut',
                              }
                        }
                      >
                        <IconComponent size={22} aria-hidden="true" />
                      </motion.div>
                    </div>

                    <h3 className="workflow-card__title">{step.title}</h3>
                    <p className="workflow-card__desc">{step.description}</p>
                  </motion.article>

                  {/* Desktop horizontal connector with draw-in & moving glowing dot */}
                  {hasNext && (
                    <div className="workflow-connector-h" aria-hidden="true">
                      <svg viewBox="0 0 60 24" fill="none" className="workflow-connector-h__svg">
                        <defs>
                          <linearGradient
                            id={`wf-line-grad-${index}`}
                            x1="0"
                            y1="12"
                            x2="54"
                            y2="12"
                            gradientUnits="userSpaceOnUse"
                          >
                            <stop offset="0%" stopColor="#173A68" stopOpacity="0.48" />
                            <stop offset="100%" stopColor="#F2A65A" stopOpacity="0.98" />
                          </linearGradient>
                        </defs>
                        <motion.path
                          d="M 2 12 L 50 12"
                          className="wf-dash-flow"
                          stroke={`url(#wf-line-grad-${index})`}
                          strokeWidth="2.4"
                          strokeLinecap="round"
                          strokeDasharray="5 5"
                          initial={shouldReduceMotion ? false : { pathLength: 0, opacity: 0 }}
                          whileInView={{ pathLength: 1, opacity: 1 }}
                          viewport={{ once: true, amount: 0.3 }}
                          transition={
                            shouldReduceMotion
                              ? { duration: 0.25 }
                              : {
                                  pathLength: { duration: 0.6, delay: 0.15 + index * 0.1 },
                                  opacity: { duration: 0.4, delay: 0.15 + index * 0.1 },
                                }
                          }
                        />
                        {!shouldReduceMotion && (
                          <circle r="3.2" fill="#F2A65A" stroke="#FFFFFF" strokeWidth="1.2">
                            <animateMotion
                              dur="2.1s"
                              begin={`${index * 0.28}s`}
                              repeatCount="indefinite"
                              path="M 2 12 L 50 12"
                            />
                          </circle>
                        )}
                      </svg>
                      <span className="workflow-connector-h__arrow">
                        <ArrowRight size={12} />
                      </span>
                    </div>
                  )}

                  {/* Mobile / tablet vertical connector */}
                  {hasNext && (
                    <div className="workflow-connector-v" aria-hidden="true">
                      <span className="workflow-connector-v__stem">
                        {!shouldReduceMotion && (
                          <motion.span
                            className="workflow-connector-v__dot"
                            animate={{ y: [-2, 20], opacity: [0.2, 1, 0.2] }}
                            transition={{
                              duration: 1.5,
                              delay: index * 0.2,
                              repeat: Infinity,
                              ease: 'easeInOut',
                            }}
                          />
                        )}
                      </span>
                      <span className="workflow-connector-v__arrow">
                        <ArrowDown size={14} />
                      </span>
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          {/* Desktop curved feedback loop from Step 4 back to Step 2 */}
          <div
            className={`workflow-feedback-desktop ${
              loopHighlighted ? 'workflow-feedback-desktop--active' : ''
            }`}
            aria-label="Feedback loop from Client Clarification System back to AI Requirement Analysis"
          >
            <svg
              className="workflow-feedback-desktop__svg"
              viewBox="0 0 1000 108"
              fill="none"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <defs>
                <linearGradient id="wf-loop-grad" x1="700" y1="10" x2="300" y2="10" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#F2A65A" />
                  <stop offset="50%" stopColor="#B45F14" />
                  <stop offset="100%" stopColor="#173A68" />
                </linearGradient>
              </defs>
              <path
                d={FEEDBACK_ARC_PATH}
                stroke="#F2A65A"
                strokeOpacity="0.22"
                strokeWidth="8"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
              <motion.path
                d={FEEDBACK_ARC_PATH}
                className="wf-loop-dash-flow"
                stroke="url(#wf-loop-grad)"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeDasharray="8 6"
                vectorEffect="non-scaling-stroke"
                initial={shouldReduceMotion ? false : { pathLength: 0 }}
                whileInView={{ pathLength: 1 }}
                viewport={{ once: true, amount: 0.4 }}
                transition={
                  shouldReduceMotion
                    ? { duration: 0.3 }
                    : { pathLength: { duration: 1.1, ease: 'easeOut' } }
                }
              />
              {!shouldReduceMotion && (
                <circle r="4.5" fill="#F2A65A" stroke="#FFFFFF" strokeWidth="1.5">
                  <animateMotion dur="3.4s" repeatCount="indefinite" path={FEEDBACK_ARC_PATH} />
                </circle>
              )}
              <path
                d="M 294 20 L 300 8 L 306 20"
                stroke="#173A68"
                strokeWidth="2.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
            </svg>

            <div className="workflow-feedback-pill">
              <motion.span
                className="workflow-feedback-pill__icon"
                aria-hidden="true"
                animate={shouldReduceMotion ? undefined : { rotate: -360 }}
                transition={
                  shouldReduceMotion
                    ? undefined
                    : { duration: 9, repeat: Infinity, ease: 'linear' }
                }
              >
                <RefreshCw size={14} />
              </motion.span>
              <span>
                Iterative Feedback Loop: Client responses (04) re-enter AI Analysis (02)
              </span>
            </div>
          </div>

          {/* Mobile / tablet clear loop summary card */}
          <div className="workflow-feedback-mobile">
            <div className="workflow-feedback-pill workflow-feedback-pill--mobile">
              <div className="workflow-feedback-mobile__route" aria-hidden="true">
                <span className="workflow-feedback-mobile__node">04 Client Responses</span>
                <span className="workflow-feedback-mobile__track">
                  <motion.span
                    className="workflow-feedback-pill__icon"
                    animate={shouldReduceMotion ? undefined : { rotate: -360 }}
                    transition={
                      shouldReduceMotion
                        ? undefined
                        : { duration: 9, repeat: Infinity, ease: 'linear' }
                    }
                  >
                    <RefreshCw size={13} />
                  </motion.span>
                </span>
                <span className="workflow-feedback-mobile__node workflow-feedback-mobile__node--target">
                  02 AI Analysis
                </span>
              </div>
              <span className="workflow-feedback-mobile__caption">
                <strong>Feedback Loop:</strong> Client responses &amp; documents cycle back to
                refine AI Requirement Analysis.
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

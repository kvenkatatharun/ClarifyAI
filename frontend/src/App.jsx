import { Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { MotionConfig, motion, useReducedMotion } from 'framer-motion'
import { ProtectedRoute } from './components/ProtectedRoute'
import { AuthProvider, getDashboardPathForRole, useAuth } from './context/AuthContext'
import { HomePage } from './pages/HomePage'
import './App.css'

const DashboardPage = lazy(() =>
  import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })),
)
const ForgotPasswordPage = lazy(() =>
  import('./pages/ForgotPasswordPage').then((m) => ({ default: m.ForgotPasswordPage })),
)
const LoginPage = lazy(() =>
  import('./pages/LoginPage').then((m) => ({ default: m.LoginPage })),
)
const RecoverAccountPage = lazy(() =>
  import('./pages/RecoverAccountPage').then((m) => ({ default: m.RecoverAccountPage })),
)
const RegisterPage = lazy(() =>
  import('./pages/RegisterPage').then((m) => ({ default: m.RegisterPage })),
)
const ResetPasswordPage = lazy(() =>
  import('./pages/ResetPasswordPage').then((m) => ({ default: m.ResetPasswordPage })),
)

function RouteSuspenseFallback() {
  return (
    <div className="route-guard-screen" role="status" aria-live="polite">
      <div className="route-guard-card">
        <p className="route-guard-text">Loading ClarifyAI...</p>
      </div>
    </div>
  )
}

const FLOATING_BUBBLES = [
  {
    className: 'ambient-bubble ambient-bubble--lg-navy',
    animate: { x: [0, 26, -12, 0], y: [0, 18, -10, 0], scale: [1, 1.05, 0.98, 1] },
    duration: 24,
  },
  {
    className: 'ambient-bubble ambient-bubble--lg-orange',
    animate: { x: [0, -24, 10, 0], y: [0, -18, 14, 0], scale: [1, 1.06, 0.99, 1] },
    duration: 28,
  },
  {
    className: 'ambient-bubble ambient-bubble--lg-lower',
    animate: { x: [0, 22, -8, 0], y: [0, -20, 12, 0], scale: [1, 1.04, 1] },
    duration: 26,
  },
  {
    className: 'ambient-bubble ambient-bubble--md ambient-bubble--md-1',
    animate: { x: [0, 14, -6, 0], y: [0, -24, -8, 0] },
    duration: 14,
  },
  {
    className: 'ambient-bubble ambient-bubble--md ambient-bubble--md-2',
    animate: { x: [0, -16, 8, 0], y: [0, -20, 10, 0] },
    duration: 16,
  },
  {
    className: 'ambient-bubble ambient-bubble--md ambient-bubble--md-3',
    animate: { x: [0, -12, 10, 0], y: [0, -26, -6, 0] },
    duration: 18,
  },
  {
    className: 'ambient-bubble ambient-bubble--sm ambient-bubble--sm-1',
    animate: { x: [0, 10, -8, 0], y: [0, -18, 6, 0] },
    duration: 11,
  },
  {
    className: 'ambient-bubble ambient-bubble--sm ambient-bubble--sm-2',
    animate: { x: [0, 12, -5, 0], y: [0, -16, 8, 0] },
    duration: 13,
  },
  {
    className: 'ambient-bubble ambient-bubble--sm ambient-bubble--sm-3',
    animate: { x: [0, -14, 6, 0], y: [0, -14, 9, 0] },
    duration: 12,
  },
  {
    className: 'ambient-bubble ambient-bubble--tiny ambient-bubble--tiny-1',
    animate: { x: [0, 8, -4, 0], y: [0, -14, 4, 0], opacity: [0.55, 0.9, 0.55] },
    duration: 9,
  },
  {
    className: 'ambient-bubble ambient-bubble--tiny ambient-bubble--tiny-2',
    animate: { x: [0, 9, -6, 0], y: [0, -12, 5, 0], opacity: [0.5, 0.85, 0.5] },
    duration: 10,
  },
  {
    className: 'ambient-bubble ambient-bubble--tiny ambient-bubble--tiny-3',
    animate: { x: [0, -10, 4, 0], y: [0, -16, 4, 0], opacity: [0.55, 0.92, 0.55] },
    duration: 9.5,
  },
]

const BACKGROUND_SPARKLES = [
  { className: 'ambient-sparkle ambient-sparkle--1', color: '#F2A65A', size: 12, delay: 0 },
  { className: 'ambient-sparkle ambient-sparkle--2', color: '#173A68', size: 11, delay: 1.4 },
  { className: 'ambient-sparkle ambient-sparkle--3', color: '#F2A65A', size: 13, delay: 2.1 },
  { className: 'ambient-sparkle ambient-sparkle--4', color: '#27538E', size: 10, delay: 0.8 },
]

function AmbientBubbleField() {
  const shouldReduceMotion = useReducedMotion()

  return (
    <div className="ambient-canvas" aria-hidden="true">
      {FLOATING_BUBBLES.map((bubble, idx) => (
        <motion.span
          key={idx}
          className={bubble.className}
          animate={shouldReduceMotion ? undefined : bubble.animate}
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

      {BACKGROUND_SPARKLES.map((sparkle, idx) => (
        <motion.span
          key={idx}
          className={sparkle.className}
          animate={
            shouldReduceMotion
              ? undefined
              : {
                  scale: [0.75, 1.2, 0.75],
                  opacity: [0.35, 0.9, 0.35],
                  rotate: [0, 22, 0],
                }
          }
          transition={
            shouldReduceMotion
              ? undefined
              : {
                  duration: 3.8,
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

function RoleDashboardRedirect() {
  const { role } = useAuth()
  const target = getDashboardPathForRole(role) || '/login'
  return <Navigate to={target} replace />
}

export function App() {
  return (
    <BrowserRouter>
      <MotionConfig reducedMotion="user">
        <AuthProvider>
          <div className="app-shell">
            <a href="#main-content" className="skip-link">
              Skip to main content
            </a>

            <AmbientBubbleField />

            <Suspense fallback={<RouteSuspenseFallback />}>
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/register" element={<RegisterPage />} />
                <Route path="/login" element={<LoginPage />} />
                <Route path="/forgot-password" element={<ForgotPasswordPage />} />
                <Route path="/recover-account" element={<RecoverAccountPage />} />
                <Route path="/reset-password" element={<ResetPasswordPage />} />
                <Route
                  path="/dashboard"
                  element={
                    <ProtectedRoute>
                      <RoleDashboardRedirect />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/client/dashboard"
                  element={
                    <ProtectedRoute requiredRole="client">
                      <DashboardPage key="client" expectedRole="client" />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/developer/dashboard"
                  element={
                    <ProtectedRoute requiredRole="developer">
                      <DashboardPage key="developer" expectedRole="developer" />
                    </ProtectedRoute>
                  }
                />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </div>
        </AuthProvider>
      </MotionConfig>
    </BrowserRouter>
  )
}

export default App

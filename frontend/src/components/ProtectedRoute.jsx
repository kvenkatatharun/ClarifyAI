import { Navigate, useLocation } from 'react-router-dom'
import { Loader2, ShieldCheck } from 'lucide-react'
import { getDashboardPathForRole, useAuth } from '../context/AuthContext'

export function ProtectedRoute({ children, requiredRole = null }) {
  const { accessToken, role, isAuthenticated, sessionVerified, verifying } = useAuth()
  const location = useLocation()

  if (!accessToken || !isAuthenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{
          from: location.pathname,
          notice: 'Please complete sign-in and OTP verification to open your Dashboard.',
        }}
      />
    )
  }

  if (verifying && !sessionVerified) {
    return (
      <div className="route-guard-screen" role="status" aria-live="polite">
        <div className="route-guard-card">
          <span className="route-guard-icon" aria-hidden="true">
            <ShieldCheck size={24} />
          </span>
          <div className="route-guard-spinner" aria-hidden="true">
            <Loader2 size={20} className="spin-icon" />
          </div>
          <p className="route-guard-text">Verifying your authenticated session...</p>
        </div>
      </div>
    )
  }

  const verifiedRole = role || null
  if (!getDashboardPathForRole(verifiedRole)) {
    return <Navigate to="/login" replace />
  }

  if (requiredRole && verifiedRole !== requiredRole) {
    const ownPath = getDashboardPathForRole(verifiedRole) || '/login'
    return <Navigate to={ownPath} replace />
  }

  return children
}

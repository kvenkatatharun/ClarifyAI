import { useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { Loader2, ShieldCheck } from 'lucide-react'
import { getDashboardPathForRole, useAuth } from '../context/AuthContext'
import { authApi } from '../services/api'

export function ProtectedRoute({ children, requiredRole = null }) {
  const { accessToken, isAuthenticated, clearSession } = useAuth()
  const location = useLocation()
  const [verifiedAuth, setVerifiedAuth] = useState(null) // { token, role }
  const [deniedToken, setDeniedToken] = useState(null)

  useEffect(() => {
    if (!accessToken || deniedToken === accessToken || verifiedAuth?.token === accessToken) {
      return undefined
    }

    let cancelled = false
    authApi
      .me(accessToken)
      .then((res) => {
        if (cancelled) return
        const verifiedRole = res.user?.role || res.role || null
        if (!getDashboardPathForRole(verifiedRole)) {
          clearSession()
          setDeniedToken(accessToken)
          return
        }
        setVerifiedAuth({ token: accessToken, role: verifiedRole })
      })
      .catch(() => {
        if (!cancelled) {
          clearSession()
          setDeniedToken(accessToken)
        }
      })

    return () => {
      cancelled = true
    }
  }, [accessToken, verifiedAuth, deniedToken, clearSession])

  if (!accessToken || !isAuthenticated || deniedToken === accessToken) {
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

  if (!verifiedAuth || verifiedAuth.token !== accessToken) {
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

  if (requiredRole && verifiedAuth.role !== requiredRole) {
    const ownPath = getDashboardPathForRole(verifiedAuth.role) || '/login'
    return <Navigate to={ownPath} replace />
  }

  return children
}

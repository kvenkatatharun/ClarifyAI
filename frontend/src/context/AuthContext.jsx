/* eslint-disable react-refresh/only-export-components */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { authApi } from '../services/api'

const STORAGE_KEY = 'clarifyai_verified_session'

const AuthContext = createContext(null)

export function getDashboardPathForRole(role) {
  if (role === 'developer') return '/developer/dashboard'
  if (role === 'client') return '/client/dashboard'
  return null
}

function readStoredSession() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed.accessToken !== 'string' || !parsed.accessToken) {
      return null
    }
    return parsed
  } catch {
    return null
  }
}

function writeStoredSession(value) {
  try {
    if (!value) {
      window.localStorage.removeItem(STORAGE_KEY)
    } else {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(value))
    }
  } catch {
    // Ignore storage errors
  }
}

export function AuthProvider({ children }) {
  const [sessionState, setSessionState] = useState(() => readStoredSession())
  const [verifiedToken, setVerifiedToken] = useState(null)
  const [verifying, setVerifying] = useState(() => Boolean(readStoredSession()?.accessToken))

  const clearSession = useCallback(() => {
    writeStoredSession(null)
    setSessionState(null)
    setVerifiedToken(null)
    setVerifying(false)
  }, [])

  const setVerifiedSession = useCallback((session, user, verifiedAt = null) => {
    if (!session?.access_token || !user || !getDashboardPathForRole(user.role)) return
    const payload = {
      accessToken: session.access_token,
      expiresAt: session.expires_at ?? null,
      user,
      verifiedAt: verifiedAt ?? new Date().toISOString(),
    }
    writeStoredSession(payload)
    setSessionState(payload)
    setVerifiedToken(session.access_token)
    setVerifying(false)
  }, [])

  useEffect(() => {
    const token = sessionState?.accessToken
    if (!token || verifiedToken === token) {
      return undefined
    }

    let cancelled = false
    authApi
      .me(token)
      .then((res) => {
        if (cancelled) return
        if (!getDashboardPathForRole(res.user?.role)) {
          clearSession()
          return
        }
        const updated = {
          accessToken: token,
          expiresAt: sessionState?.expiresAt ?? null,
          user: res.user,
          verifiedAt: res.verified_at ?? null,
        }
        writeStoredSession(updated)
        setSessionState(updated)
        setVerifiedToken(token)
        setVerifying(false)
      })
      .catch((err) => {
        if (cancelled) return
        if (err?.status === 401 || err?.status === 403 || err?.status === 404) {
          clearSession()
        } else {
          setVerifiedToken(token)
          setVerifying(false)
        }
      })

    return () => {
      cancelled = true
    }
    // Verify once on initial mount when restoring a persisted session
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const updateUser = useCallback((partialUser) => {
    if (!partialUser) return
    setSessionState((prev) => {
      if (!prev) return prev
      const next = {
        ...prev,
        user: { ...prev.user, ...partialUser },
      }
      writeStoredSession(next)
      return next
    })
  }, [])

  const logout = useCallback(async () => {
    const token = sessionState?.accessToken
    try {
      if (token) {
        await authApi.logout(token)
      }
    } catch {
      // Clear local session even if server logout call fails
    } finally {
      clearSession()
    }
  }, [clearSession, sessionState?.accessToken])

  const role = sessionState?.user?.role ?? null
  const dashboardPath = getDashboardPathForRole(role)
  const accessToken = sessionState?.accessToken ?? null
  const user = sessionState?.user ?? null
  const verifiedAt = sessionState?.verifiedAt ?? null

  const value = useMemo(
    () => ({
      accessToken,
      user,
      role,
      dashboardPath,
      verifiedAt,
      isAuthenticated: Boolean(accessToken && user && dashboardPath),
      sessionVerified: Boolean(accessToken && verifiedToken === accessToken),
      verifying,
      setVerifiedSession,
      updateUser,
      clearSession,
      logout,
    }),
    [
      accessToken,
      user,
      role,
      dashboardPath,
      verifiedAt,
      verifiedToken,
      verifying,
      setVerifiedSession,
      updateUser,
      clearSession,
      logout,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider')
  }
  return ctx
}

import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import * as authApi from '../api/auth'
import { ApiError, clearCsrfState, setUnauthorizedHandler } from '../api/client'
import type { LoginRequest, UserMeResponse } from '../types/auth'
import { AuthContext, type AuthContextValue } from './auth-context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserMeResponse | null>(null)
  const [isInitializing, setIsInitializing] = useState<boolean>(true)
  const [sessionNotice, setSessionNotice] = useState<string | null>(null)

  const handleUnauthorized = useCallback((message: string) => {
    setUser(null)
    setSessionNotice(message)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(handleUnauthorized)
    return () => {
      setUnauthorizedHandler(null)
    }
  }, [handleUnauthorized])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    async function hydrateSession() {
      try {
        const me = await authApi.getMe({
          signal: controller.signal,
          skipUnauthorizedHandler: true,
        })
        if (!active) return
        setUser(me)
      } catch (err) {
        if (!active) return
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (err instanceof ApiError && err.status === 401) {
          setUser(null)
        } else {
          setSessionNotice(
            err instanceof Error ? err.message : 'Unable to check current session.',
          )
        }
      } finally {
        if (active) {
          setIsInitializing(false)
        }
      }
    }

    void hydrateSession()

    return () => {
      active = false
      controller.abort()
    }
  }, [])

  const clearSessionNotice = useCallback(() => {
    setSessionNotice(null)
  }, [])

  const loginWithCredentials = useCallback(async (credentials: LoginRequest) => {
    const result = await authApi.login(credentials)
    setUser(result.user)
    setSessionNotice(null)
  }, [])

  const logoutSession = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // Session cookies or token_version may already be expired/invalidated
    } finally {
      clearCsrfState()
      setUser(null)
      setSessionNotice(null)
    }
  }, [])

  const setUserProfile = useCallback((nextUser: UserMeResponse) => {
    setUser(nextUser)
  }, [])

  const refreshUser = useCallback(async (): Promise<UserMeResponse | null> => {
    const me = await authApi.getMe()
    setUser(me)
    return me
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isInitializing,
      sessionNotice,
      clearSessionNotice,
      loginWithCredentials,
      logoutSession,
      setUserProfile,
      refreshUser,
    }),
    [
      user,
      isInitializing,
      sessionNotice,
      clearSessionNotice,
      loginWithCredentials,
      logoutSession,
      setUserProfile,
      refreshUser,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

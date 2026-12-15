import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import * as authApi from '../api/auth'
import { ApiError, clearCsrfState, setUnauthorizedHandler } from '../api/client'
import type { LoginRequest, UserMeResponse, UserMembershipItem } from '../types/auth'
import { AuthContext, type AuthContextValue } from './auth-context'

const ACTIVE_ORG_STORAGE_KEY = 'trackedge_active_org_id'

function readStoredOrgId(): string | null {
  try {
    return sessionStorage.getItem(ACTIVE_ORG_STORAGE_KEY)
  } catch {
    return null
  }
}

function writeStoredOrgId(orgId: string | null): void {
  try {
    if (orgId) {
      sessionStorage.setItem(ACTIVE_ORG_STORAGE_KEY, orgId)
    } else {
      sessionStorage.removeItem(ACTIVE_ORG_STORAGE_KEY)
    }
  } catch {
    // Ignore restricted storage contexts
  }
}

function resolveInitialOrgId(memberships: UserMembershipItem[]): string | null {
  if (memberships.length === 0) {
    return null
  }
  if (memberships.length === 1) {
    return memberships[0].organization_id
  }
  const stored = readStoredOrgId()
  if (stored && memberships.some((m) => m.organization_id === stored)) {
    return stored
  }
  return null
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserMeResponse | null>(null)
  const [activeOrgId, setActiveOrgId] = useState<string | null>(null)
  const [isInitializing, setIsInitializing] = useState<boolean>(true)
  const [sessionNotice, setSessionNotice] = useState<string | null>(null)

  const handleUnauthorized = useCallback((message: string) => {
    setUser(null)
    setActiveOrgId(null)
    writeStoredOrgId(null)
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
        const resolvedOrgId = resolveInitialOrgId(me.memberships)
        setActiveOrgId(resolvedOrgId)
        writeStoredOrgId(resolvedOrgId)
      } catch (err) {
        if (!active) return
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (err instanceof ApiError && err.status === 401) {
          setUser(null)
          setActiveOrgId(null)
          writeStoredOrgId(null)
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

  const activeOrg = useMemo<UserMembershipItem | null>(() => {
    if (!user || !activeOrgId) return null
    return user.memberships.find((m) => m.organization_id === activeOrgId) ?? null
  }, [user, activeOrgId])

  const clearSessionNotice = useCallback(() => {
    setSessionNotice(null)
  }, [])

  const loginWithCredentials = useCallback(async (credentials: LoginRequest) => {
    const result = await authApi.login(credentials)
    setUser(result.user)
    setSessionNotice(null)
    const resolvedOrgId = resolveInitialOrgId(result.user.memberships)
    setActiveOrgId(resolvedOrgId)
    writeStoredOrgId(resolvedOrgId)
  }, [])

  const logoutSession = useCallback(async () => {
    try {
      await authApi.logout()
    } catch {
      // Session cookies or token_version may already be expired/invalidated
    } finally {
      clearCsrfState()
      setUser(null)
      setActiveOrgId(null)
      writeStoredOrgId(null)
      setSessionNotice(null)
    }
  }, [])

  const selectOrganization = useCallback(
    (organizationId: string) => {
      if (!user) return
      const match = user.memberships.find((m) => m.organization_id === organizationId)
      if (!match) return
      setActiveOrgId(match.organization_id)
      writeStoredOrgId(match.organization_id)
    },
    [user],
  )

  const requestSwitchOrganization = useCallback(() => {
    if (!user || user.memberships.length <= 1) return
    setActiveOrgId(null)
    writeStoredOrgId(null)
  }, [user])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      activeOrg,
      isInitializing,
      sessionNotice,
      clearSessionNotice,
      loginWithCredentials,
      logoutSession,
      selectOrganization,
      requestSwitchOrganization,
    }),
    [
      user,
      activeOrg,
      isInitializing,
      sessionNotice,
      clearSessionNotice,
      loginWithCredentials,
      logoutSession,
      selectOrganization,
      requestSwitchOrganization,
    ],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

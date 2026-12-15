import { createContext, useContext } from 'react'
import type { LoginRequest, UserMeResponse, UserMembershipItem } from '../types/auth'

export interface AuthContextValue {
  user: UserMeResponse | null
  activeOrg: UserMembershipItem | null
  isInitializing: boolean
  sessionNotice: string | null
  clearSessionNotice: () => void
  loginWithCredentials: (credentials: LoginRequest) => Promise<void>
  logoutSession: () => Promise<void>
  selectOrganization: (organizationId: string) => void
  requestSwitchOrganization: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider.')
  }
  return ctx
}

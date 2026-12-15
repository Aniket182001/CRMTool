import { LoginScreen } from './components/auth/LoginScreen'
import { OrgSelectorScreen } from './components/auth/OrgSelectorScreen'
import { WorkspaceShell } from './components/layout/WorkspaceShell'
import { AuthProvider } from './context/AuthProvider'
import { useAuth } from './context/auth-context'

function AppGate() {
  const { user, activeOrg, isInitializing } = useAuth()

  if (isInitializing) {
    return (
      <div
        className="min-h-screen flex items-center justify-center px-4"
        style={{ backgroundColor: 'var(--te-canvas)' }}
      >
        <div className="flex items-center gap-2.5 text-[14px]" style={{ color: 'var(--te-ink-muted)' }}>
          <span
            className="inline-block h-4 w-4 rounded-full border-2 border-[#1D5BD6] border-t-transparent animate-spin"
            aria-hidden="true"
          />
          <span>Restoring session...</span>
        </div>
      </div>
    )
  }

  if (!user) {
    return <LoginScreen />
  }

  if (!activeOrg) {
    return <OrgSelectorScreen />
  }

  return <WorkspaceShell key={activeOrg.organization_id} />
}

export default function App() {
  return (
    <AuthProvider>
      <AppGate />
    </AuthProvider>
  )
}

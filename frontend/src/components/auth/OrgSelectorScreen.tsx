import { useState } from 'react'
import trackEdgeLogo from '../../assets/trackedge-logo.png'
import { useAuth } from '../../context/auth-context'

export function OrgSelectorScreen() {
  const { user, selectOrganization, logoutSession } = useAuth()
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  if (!user) return null

  const memberships = user.memberships

  async function handleLogout() {
    if (isLoggingOut) return
    setIsLoggingOut(true)
    await logoutSession()
  }

  return (
    <div
      className="te-auth-scope min-h-screen flex items-start sm:items-center justify-center px-4 py-10 sm:py-12"
      style={{
        backgroundColor: 'var(--te-canvas)',
        backgroundImage:
          'radial-gradient(circle at 20% 20%, rgba(39, 95, 206, 0.06), transparent 45%)',
      }}
    >
      <main
        className="w-full max-w-[440px] rounded-2xl bg-white p-7 sm:p-8 border"
        style={{
          borderColor: 'var(--te-border-subtle)',
          boxShadow: '0 12px 32px rgba(6, 26, 40, 0.08)',
        }}
      >
        <div className="flex items-center justify-between gap-4 pb-5 border-b" style={{ borderColor: 'var(--te-border-subtle)' }}>
          <img src={trackEdgeLogo} alt="TrackEdge CRM" className="h-8 w-auto object-contain" />
          <button
            type="button"
            onClick={() => void handleLogout()}
            disabled={isLoggingOut}
            className="te-btn rounded-lg border px-3 py-1.5 text-[13px] font-medium transition-colors hover:bg-black/[0.03] disabled:opacity-60 cursor-pointer"
            style={{
              borderColor: 'var(--te-border-subtle)',
              color: 'var(--te-ink-ui)',
            }}
          >
            {isLoggingOut ? 'Signing out...' : 'Sign out'}
          </button>
        </div>

        {memberships.length === 0 ? (
          <div className="pt-6">
            <h1
              className="text-[19px] font-semibold tracking-[-0.015em]"
              style={{ color: 'var(--te-ink-primary)' }}
            >
              No Active Organization
            </h1>
            <p className="text-[14px] mt-2 leading-relaxed" style={{ color: 'var(--te-ink-secondary)' }}>
              Signed in as <span className="font-medium text-[#16181D]">{user.name}</span> ({user.email}),
              but your account does not currently belong to any active organization.
            </p>
            <p className="text-[13px] mt-3" style={{ color: 'var(--te-ink-muted)' }}>
              Ask an organization administrator to activate or add your membership.
            </p>
          </div>
        ) : (
          <div className="pt-6">
            <h1
              className="text-[20px] font-semibold tracking-[-0.02em]"
              style={{ color: 'var(--te-ink-primary)' }}
            >
              Select an Organization
            </h1>
            <p className="text-[13px] mt-1 mb-5" style={{ color: 'var(--te-ink-muted)' }}>
              Signed in as {user.name}. Choose which workspace to open.
            </p>

            <div className="space-y-2.5">
              {memberships.map((membership) => (
                <button
                  key={membership.organization_id}
                  type="button"
                  onClick={() => selectOrganization(membership.organization_id)}
                  className="te-btn w-full flex items-center justify-between gap-3 rounded-xl border bg-white px-4 py-3 text-left transition-colors hover:bg-[#F7F8FA] hover:border-[#C7D7FA] cursor-pointer"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                >
                  <div className="min-w-0">
                    <div
                      className="text-[14px] font-medium truncate"
                      style={{ color: 'var(--te-ink-primary)' }}
                    >
                      {membership.organization_name}
                    </div>
                  </div>
                  <span
                    className="shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold tracking-wide"
                    style={
                      membership.role === 'ADMIN'
                        ? {
                            backgroundColor: 'rgba(39, 95, 206, 0.09)',
                            color: '#1D5BD6',
                          }
                        : {
                            backgroundColor: 'rgba(22, 24, 29, 0.05)',
                            color: '#4A5568',
                          }
                    }
                  >
                    {membership.role}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}
      </main>
    </div>
  )
}

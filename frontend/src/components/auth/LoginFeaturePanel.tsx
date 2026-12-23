import loginPageBg from '../../assets/login-page-bg.jpg'
import trackEdgeLogo from '../../assets/trackedge-logo.png'

export function LoginFeaturePanel() {
  return (
    <aside aria-label="TrackEdge ERP overview" className="p-1.5 sm:p-2 lg:p-2 flex min-h-[260px] lg:h-dvh">
      <div className="relative w-full h-full flex flex-col justify-between gap-6 p-6 sm:p-8 lg:p-9 rounded-[20px] overflow-hidden border border-black/[0.06]">
        {/* Full-bleed background artwork scaled cleanly to fill the rounded frame */}
        <img
          src={loginPageBg}
          alt=""
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 h-full w-full object-cover object-center"
        />

        {/* Subtle top/bottom scrim for crisp white text contrast without obscuring the artwork */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              'linear-gradient(180deg, rgba(10, 26, 68, 0.42) 0%, rgba(10, 26, 68, 0.06) 44%, rgba(10, 26, 68, 0.58) 100%)',
          }}
        />

        {/* Top brand lockup + tagline */}
        <div className="relative z-10 space-y-3.5 max-w-[380px]">
          <div className="inline-flex items-center justify-center rounded-xl bg-white/95 px-3 py-2 shadow-sm">
            <img
              src={trackEdgeLogo}
              alt="TrackEdge ERP"
              className="h-7 w-auto object-contain"
            />
          </div>

          <div className="space-y-1">
            <div className="text-[15px] sm:text-[16px] font-semibold tracking-wide text-white uppercase">
              TrackEdge ERP
            </div>
            <p className="text-[14.5px] sm:text-[16px] leading-snug text-white/90">
              Tracking every inquiry, follow-up, and enrollment has never been easier.
            </p>
          </div>
        </div>

        {/* Open space letting the background artwork breathe */}
        <div className="relative z-10 hidden lg:block lg:flex-1" aria-hidden="true" />

        {/* Bottom 2-column overview footer matching reference layout */}
        <div className="relative z-10 grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-6 pt-2">
          <div className="space-y-1">
            <h2 className="text-[13px] font-semibold text-white">
              4-Pane Workspace
            </h2>
            <p className="text-[12.5px] leading-relaxed text-white/80">
              Pipeline queues, follow-up radar, services &amp; timelines in one place.
            </p>
          </div>

          <div className="space-y-1">
            <h2 className="text-[13px] font-semibold text-white">
              More Than Just an ERP
            </h2>
            <p className="text-[12.5px] leading-relaxed text-white/80">
              Built-in WhatsApp &amp; Outlook templates, universal lookup, and service tracking.
            </p>
          </div>
        </div>
      </div>
    </aside>
  )
}

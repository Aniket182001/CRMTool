import { useEffect, useState } from 'react'

export type ViewportTier = 'mobile' | 'md' | 'lg' | 'xl'

function getViewportTier(): ViewportTier {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return 'xl'
  }
  if (window.matchMedia('(min-width: 1280px)').matches) return 'xl'
  if (window.matchMedia('(min-width: 1024px)').matches) return 'lg'
  if (window.matchMedia('(min-width: 768px)').matches) return 'md'
  return 'mobile'
}

export function useViewportTier(): ViewportTier {
  const [tier, setTier] = useState<ViewportTier>(() => getViewportTier())

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return
    }
    const queries = [
      window.matchMedia('(min-width: 1280px)'),
      window.matchMedia('(min-width: 1024px)'),
      window.matchMedia('(min-width: 768px)'),
    ]

    function handleChange() {
      setTier(getViewportTier())
    }

    for (const mq of queries) {
      mq.addEventListener('change', handleChange)
    }

    return () => {
      for (const mq of queries) {
        mq.removeEventListener('change', handleChange)
      }
    }
  }, [])

  return tier
}

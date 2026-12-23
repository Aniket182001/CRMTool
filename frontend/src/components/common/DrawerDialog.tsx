import { type ReactNode, useEffect, useRef } from 'react'

interface DrawerDialogProps {
  open: boolean
  onClose: () => void
  ariaLabel: string
  children: ReactNode
}

function isOutsideRect(clientX: number, clientY: number, el: HTMLElement): boolean {
  const r = el.getBoundingClientRect()
  return clientX < r.left || clientX > r.right || clientY < r.top || clientY > r.bottom
}

export function DrawerDialog({ open, onClose, ariaLabel, children }: DrawerDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return

    if (open && !dialog.open) {
      dialog.showModal()
    } else if (!open && dialog.open) {
      dialog.close()
    }
  }, [open])

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if ('closedBy' in HTMLDialogElement.prototype) return

    let pressedOutside = false

    function handlePointerDown(event: PointerEvent) {
      if (!dialog) return
      pressedOutside = isOutsideRect(event.clientX, event.clientY, dialog)
    }

    function handlePointerUp(event: PointerEvent) {
      if (!dialog) return
      if (pressedOutside && isOutsideRect(event.clientX, event.clientY, dialog)) {
        dialog.close()
      }
      pressedOutside = false
    }

    dialog.addEventListener('pointerdown', handlePointerDown)
    dialog.addEventListener('pointerup', handlePointerUp)
    return () => {
      dialog.removeEventListener('pointerdown', handlePointerDown)
      dialog.removeEventListener('pointerup', handlePointerUp)
    }
  }, [])

  const closedByProps = { closedby: 'any' } as Record<string, string>

  return (
    <dialog
      ref={dialogRef}
      aria-label={ariaLabel}
      onClose={() => {
        if (dialogRef.current) {
          dialogRef.current.returnValue = ''
        }
        onClose()
      }}
      {...closedByProps}
      className="te-drawer ml-auto mr-0 my-0 h-dvh max-h-dvh w-[min(340px,88dvw)] max-w-none border-l p-0 shadow-2xl"
      style={{
        backgroundColor: 'var(--te-surface)',
        borderColor: 'var(--te-border-subtle)',
        color: 'var(--te-ink-ui)',
      }}
    >
      {open ? children : null}
    </dialog>
  )
}

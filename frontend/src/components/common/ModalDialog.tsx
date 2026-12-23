import { type ReactNode, useEffect, useRef } from 'react'

interface ModalDialogProps {
  open: boolean
  onClose: () => void
  titleId: string
  allowLightDismiss?: boolean
  maxWidthClass?: string
  children: ReactNode
}

function isOutsideDialogRect(clientX: number, clientY: number, dialog: HTMLDialogElement): boolean {
  const rect = dialog.getBoundingClientRect()
  return (
    clientX < rect.left ||
    clientX > rect.right ||
    clientY < rect.top ||
    clientY > rect.bottom
  )
}

export function ModalDialog({
  open,
  onClose,
  titleId,
  allowLightDismiss = true,
  maxWidthClass = 'max-w-[480px]',
  children,
}: ModalDialogProps) {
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
    if (!dialog || !allowLightDismiss) return
    if ('closedBy' in HTMLDialogElement.prototype) return

    let pressedOutside = false

    function handlePointerDown(event: PointerEvent) {
      if (!dialog) return
      pressedOutside = isOutsideDialogRect(event.clientX, event.clientY, dialog)
    }

    function handlePointerUp(event: PointerEvent) {
      if (!dialog) return
      if (pressedOutside && isOutsideDialogRect(event.clientX, event.clientY, dialog)) {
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
  }, [allowLightDismiss])

  const closedByProps = {
    closedby: allowLightDismiss ? 'any' : 'closerequest',
  } as Record<string, string>

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={() => {
        if (dialogRef.current) {
          dialogRef.current.returnValue = ''
        }
        onClose()
      }}
      {...closedByProps}
      className={`te-dialog m-auto w-[calc(100%-2rem)] ${maxWidthClass} max-h-[calc(100vh-2rem)] overflow-y-auto rounded-xl border p-0 text-left shadow-[0_16px_40px_rgba(17,24,39,0.14)]`}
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

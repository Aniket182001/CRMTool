import { useEffect, useId, useRef, useState } from 'react'
import {
  createTemplate,
  deleteTemplate,
  listTemplates,
  updateTemplate,
} from '../../api/templates'
import type { MessageTemplate, TemplateChannel } from '../../types/template'
import { getErrorMessage } from '../../utils/errors'
import { TEMPLATE_VARIABLES } from '../../utils/messaging'
import {
  CloseIcon,
  EditIcon,
  MailIcon,
  PlusIcon,
  RefreshIcon,
  SendIcon,
  TrashIcon,
  WhatsAppIcon,
} from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

interface TemplateManagerModalProps {
  open: boolean
  onClose: () => void
  onOpenBulkEmail: (initialTemplateId?: string) => void
}

type EditorState =
  | { mode: 'create'; channel: TemplateChannel }
  | { mode: 'edit'; template: MessageTemplate }

function insertToken(
  currentValue: string,
  token: string,
  textarea: HTMLTextAreaElement | null,
): { nextValue: string; nextCursorPos: number } {
  if (!textarea) {
    const sep = currentValue && !currentValue.endsWith(' ') && !currentValue.endsWith('\n') ? ' ' : ''
    const nextValue = `${currentValue}${sep}${token}`
    return { nextValue, nextCursorPos: nextValue.length }
  }
  const start = textarea.selectionStart ?? currentValue.length
  const end = textarea.selectionEnd ?? currentValue.length
  const nextValue = `${currentValue.slice(0, start)}${token}${currentValue.slice(end)}`
  return { nextValue, nextCursorPos: start + token.length }
}

function TemplateChannelSection({
  channel,
  templates,
  isLoading,
  editorState,
  editorName,
  editorSubject,
  editorBody,
  editorError,
  isSaving,
  deletingId,
  confirmDeleteId,
  onStartCreate,
  onStartEdit,
  onCancelEditor,
  onChangeName,
  onChangeSubject,
  onChangeBody,
  onSaveEditor,
  onRequestDelete,
  onCancelDelete,
  onConfirmDelete,
  onOpenBulkWithTemplate,
}: {
  channel: TemplateChannel
  templates: MessageTemplate[]
  isLoading: boolean
  editorState: EditorState | null
  editorName: string
  editorSubject: string
  editorBody: string
  editorError: string | null
  isSaving: boolean
  deletingId: string | null
  confirmDeleteId: string | null
  onStartCreate: (channel: TemplateChannel) => void
  onStartEdit: (template: MessageTemplate) => void
  onCancelEditor: () => void
  onChangeName: (value: string) => void
  onChangeSubject: (value: string) => void
  onChangeBody: (value: string) => void
  onSaveEditor: () => void
  onRequestDelete: (id: string) => void
  onCancelDelete: () => void
  onConfirmDelete: (id: string) => void
  onOpenBulkWithTemplate?: (templateId: string) => void
}) {
  const isEmail = channel === 'email'
  const bodyRef = useRef<HTMLTextAreaElement>(null)
  const isEditingThisChannel =
    editorState !== null &&
    ((editorState.mode === 'create' && editorState.channel === channel) ||
      (editorState.mode === 'edit' && editorState.template.channel === channel))

  function handleInsertVariable(token: string) {
    const { nextValue, nextCursorPos } = insertToken(editorBody, token, bodyRef.current)
    onChangeBody(nextValue)
    requestAnimationFrame(() => {
      if (bodyRef.current) {
        bodyRef.current.focus()
        bodyRef.current.setSelectionRange(nextCursorPos, nextCursorPos)
      }
    })
  }

  return (
    <section
      aria-label={isEmail ? 'Email Templates' : 'WhatsApp Templates'}
      className="rounded-xl border bg-[#FCFCFC] p-4 flex flex-col gap-3 min-h-[320px]"
      style={{ borderColor: 'var(--te-border-subtle)' }}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex h-7 w-7 items-center justify-center rounded-lg border ${
              isEmail
                ? 'bg-[#EFF6FF] border-[#BFDBFE] text-[#0A66FF]'
                : 'bg-[#ECFDF3] border-[#BBF7D0] text-[#15803D]'
            }`}
          >
            {isEmail ? <MailIcon className="h-3.5 w-3.5" /> : <WhatsAppIcon className="h-3.5 w-3.5" />}
          </span>
          <div>
            <h2
              className="text-[13.5px] font-semibold"
              style={{ color: 'var(--te-ink-primary)' }}
            >
              {isEmail ? 'Email Templates' : 'WhatsApp Templates'}
            </h2>
            <p className="text-[11px]" style={{ color: 'var(--te-ink-muted)' }}>
              {templates.length} {templates.length === 1 ? 'template' : 'templates'}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => onStartCreate(channel)}
          disabled={isSaving}
          className={`te-btn inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11.5px] font-semibold cursor-pointer ${
            isEmail
              ? 'te-btn-gradient bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] text-white hover:brightness-95'
              : 'border border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D] hover:bg-[#DCFCE7]'
          }`}
        >
          <PlusIcon className="h-3 w-3" />
          {isEmail ? 'New Email Template' : 'New WhatsApp Template'}
        </button>
      </div>

      {isEditingThisChannel && (
        <div
          className="rounded-xl border bg-white p-3.5 space-y-2.5 shadow-xs"
          style={{ borderColor: 'var(--te-border-subtle)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-semibold" style={{ color: 'var(--te-ink-primary)' }}>
              {editorState?.mode === 'edit'
                ? `Edit ${isEmail ? 'Email' : 'WhatsApp'} Template`
                : `Create ${isEmail ? 'Email' : 'WhatsApp'} Template`}
            </span>
            <button
              type="button"
              onClick={onCancelEditor}
              disabled={isSaving}
              className="text-[11.5px] font-medium hover:underline cursor-pointer"
              style={{ color: 'var(--te-ink-muted)' }}
            >
              Cancel
            </button>
          </div>

          {editorError && (
            <div
              role="status"
              aria-live="polite"
              className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-1.5 text-[11.5px] text-[#B91C1C]"
            >
              {editorError}
            </div>
          )}

          <div className="space-y-1">
            <label
              htmlFor={`tm-name-${channel}`}
              className="block text-[11.5px] font-medium"
              style={{ color: 'var(--te-ink-secondary)' }}
            >
              Template Name <span className="text-[#DC2626]">*</span>
            </label>
            <input
              id={`tm-name-${channel}`}
              type="text"
              value={editorName}
              onChange={(e) => onChangeName(e.target.value)}
              disabled={isSaving}
              placeholder={isEmail ? 'e.g., Brochure Mail' : 'e.g., Intro Ping'}
              className="te-input w-full rounded-md border bg-[#FCFCFC] px-2.5 py-1.5 text-[12.5px]"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            />
          </div>

          {isEmail && (
            <div className="space-y-1">
              <label
                htmlFor={`tm-subject-${channel}`}
                className="block text-[11.5px] font-medium"
                style={{ color: 'var(--te-ink-secondary)' }}
              >
                Subject
              </label>
              <input
                id={`tm-subject-${channel}`}
                type="text"
                value={editorSubject}
                onChange={(e) => onChangeSubject(e.target.value)}
                disabled={isSaving}
                placeholder="e.g., Course details for {{first_name}}"
                className="te-input w-full rounded-md border bg-[#FCFCFC] px-2.5 py-1.5 text-[12.5px]"
                style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
              />
            </div>
          )}

          <div className="space-y-1.5">
            <label
              htmlFor={`tm-body-${channel}`}
              className="block text-[11.5px] font-medium"
              style={{ color: 'var(--te-ink-secondary)' }}
            >
              Body <span className="text-[#DC2626]">*</span>
            </label>
            <textarea
              ref={bodyRef}
              id={`tm-body-${channel}`}
              rows={3}
              value={editorBody}
              onChange={(e) => onChangeBody(e.target.value)}
              disabled={isSaving}
              placeholder="Write your message template..."
              className="te-input w-full rounded-md border bg-[#FCFCFC] px-2.5 py-1.5 text-[12.5px] resize-y"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            />
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[11px] mr-0.5" style={{ color: 'var(--te-ink-muted)' }}>
                Insert:
              </span>
              {TEMPLATE_VARIABLES.map((v) => (
                <button
                  key={v.token}
                  type="button"
                  disabled={isSaving}
                  onClick={() => handleInsertVariable(v.token)}
                  title={`Insert ${v.label}`}
                  className="te-btn rounded border bg-white px-1.5 py-0.5 font-mono text-[10.5px] hover:bg-[#EFF6FF] hover:border-[#BFDBFE] hover:text-[#0A66FF] cursor-pointer"
                  style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-secondary)' }}
                >
                  {v.token}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onCancelEditor}
              disabled={isSaving}
              className="te-btn rounded-md border px-2.5 py-1 text-[12px] font-medium hover:bg-black/[0.03] cursor-pointer"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={onSaveEditor}
              disabled={isSaving}
              className="te-btn te-btn-gradient rounded-lg bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 px-3 py-1 text-[12px] font-semibold text-white disabled:opacity-60 cursor-pointer"
            >
              {isSaving ? 'Saving...' : editorState?.mode === 'edit' ? 'Save Changes' : 'Save Template'}
            </button>
          </div>
        </div>
      )}

      {isLoading ? (
        <div className="py-8 text-center text-[12.5px]" style={{ color: 'var(--te-ink-muted)' }}>
          Loading {isEmail ? 'Email' : 'WhatsApp'} templates...
        </div>
      ) : templates.length === 0 ? (
        <div
          className="rounded-lg border border-dashed bg-white px-4 py-8 text-center text-[12.5px]"
          style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-muted)' }}
        >
          No {isEmail ? 'Email' : 'WhatsApp'} templates saved yet.
        </div>
      ) : (
        <ul className="space-y-2.5 overflow-y-auto max-h-[420px] pr-0.5">
          {templates.map((tpl) => {
            const isConfirmingDelete = confirmDeleteId === tpl.id
            const isDeleting = deletingId === tpl.id
            return (
              <li
                key={tpl.id}
                className="rounded-lg border bg-white p-3 space-y-2"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p
                      className="text-[13px] font-semibold truncate"
                      style={{ color: 'var(--te-ink-primary)' }}
                    >
                      {tpl.name}
                    </p>
                    {isEmail && tpl.subject && (
                      <p className="text-[11.5px] truncate mt-0.5" style={{ color: 'var(--te-ink-secondary)' }}>
                        Subject: {tpl.subject}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    {isEmail && onOpenBulkWithTemplate && (
                      <button
                        type="button"
                        onClick={() => onOpenBulkWithTemplate(tpl.id)}
                        title="Use in Bulk Email"
                        className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-1 text-[11px] font-semibold text-[#0A66FF] hover:bg-[#DBEAFE] cursor-pointer"
                      >
                        <SendIcon className="h-3 w-3" />
                        Send Bulk
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onStartEdit(tpl)}
                      aria-label={`Edit ${tpl.name}`}
                      title="Edit template"
                      className="te-btn rounded-md border p-1.5 text-[#4A5568] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
                      style={{ borderColor: 'var(--te-border-subtle)' }}
                    >
                      <EditIcon className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onRequestDelete(tpl.id)}
                      aria-label={`Delete ${tpl.name}`}
                      title="Delete template"
                      className="te-btn rounded-md border p-1.5 text-[#B91C1C] border-[#FECACA] hover:bg-[#FEF2F2] cursor-pointer"
                    >
                      <TrashIcon className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                <p
                  className="text-[12px] leading-relaxed whitespace-pre-wrap break-words rounded-md px-2.5 py-2"
                  style={{
                    backgroundColor: 'var(--te-surface-muted)',
                    color: 'var(--te-ink-ui)',
                  }}
                >
                  {tpl.body}
                </p>

                {isConfirmingDelete && (
                  <div className="flex items-center justify-between gap-2 rounded-md border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-1.5">
                    <span className="text-[11.5px] font-medium text-[#991B1B]">
                      Delete this template?
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={onCancelDelete}
                        className="te-btn rounded border bg-white px-2 py-0.5 text-[11px] font-medium text-[#16181D] cursor-pointer"
                        style={{ borderColor: 'var(--te-border-subtle)' }}
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={isDeleting}
                        onClick={() => onConfirmDelete(tpl.id)}
                        className="te-btn rounded bg-[#DC2626] hover:bg-[#B91C1C] px-2 py-0.5 text-[11px] font-semibold text-white disabled:opacity-60 cursor-pointer"
                      >
                        {isDeleting ? 'Deleting...' : 'Confirm Delete'}
                      </button>
                    </div>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function TemplateManagerBody({
  titleId,
  onClose,
  onOpenBulkEmail,
}: {
  titleId: string
  onClose: () => void
  onOpenBulkEmail: (initialTemplateId?: string) => void
}) {
  const [reloadNonce, setReloadNonce] = useState(0)
  const [templatesState, setTemplatesState] = useState<{
    key: string
    items: MessageTemplate[]
    error: string | null
  }>({
    key: '',
    items: [],
    error: null,
  })

  const queryKey = String(reloadNonce)
  const isLoading = templatesState.key !== queryKey
  const loadError = templatesState.key === queryKey ? templatesState.error : null

  const [editorState, setEditorState] = useState<EditorState | null>(null)
  const [editorName, setEditorName] = useState('')
  const [editorSubject, setEditorSubject] = useState('')
  const [editorBody, setEditorBody] = useState('')
  const [editorError, setEditorError] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    listTemplates(undefined, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setTemplatesState({ key: queryKey, items: res.items, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setTemplatesState((prev) => ({
          key: queryKey,
          items: prev.items,
          error: getErrorMessage(err, 'Unable to load templates.'),
        }))
      })
    return () => controller.abort()
  }, [queryKey])

  const whatsappTemplates = templatesState.items.filter((t) => t.channel === 'whatsapp')
  const emailTemplates = templatesState.items.filter((t) => t.channel === 'email')

  function handleStartCreate(channel: TemplateChannel) {
    setEditorState({ mode: 'create', channel })
    setEditorName('')
    setEditorSubject('')
    setEditorBody('')
    setEditorError(null)
    setConfirmDeleteId(null)
  }

  function handleStartEdit(template: MessageTemplate) {
    setEditorState({ mode: 'edit', template })
    setEditorName(template.name)
    setEditorSubject(template.channel === 'email' ? (template.subject ?? '') : '')
    setEditorBody(template.body)
    setEditorError(null)
    setConfirmDeleteId(null)
  }

  function handleCancelEditor() {
    setEditorState(null)
    setEditorError(null)
  }

  async function handleSaveEditor() {
    if (!editorState || isSaving) return
    setEditorError(null)

    const trimmedName = editorName.trim()
    const trimmedBody = editorBody.trim()
    const trimmedSubject = editorSubject.trim()

    if (!trimmedName) {
      setEditorError('Template name is required.')
      return
    }
    if (!trimmedBody) {
      setEditorError('Template body is required.')
      return
    }

    setIsSaving(true)
    try {
      if (editorState.mode === 'create') {
        const created = await createTemplate({
          channel: editorState.channel,
          name: trimmedName,
          subject: editorState.channel === 'email' ? (trimmedSubject || null) : null,
          body: trimmedBody,
        })
        setTemplatesState((prev) => ({
          key: queryKey,
          items: [created, ...prev.items.filter((item) => item.id !== created.id)],
          error: null,
        }))
      } else {
        const channel = editorState.template.channel
        const updated = await updateTemplate(editorState.template.id, {
          name: trimmedName,
          subject: channel === 'email' ? (trimmedSubject || null) : null,
          body: trimmedBody,
        })
        setTemplatesState((prev) => ({
          key: queryKey,
          items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
          error: null,
        }))
      }
      setEditorState(null)
    } catch (err) {
      setEditorError(getErrorMessage(err, 'Failed to save template.'))
    } finally {
      setIsSaving(false)
    }
  }

  async function handleConfirmDelete(id: string) {
    if (deletingId) return
    setActionError(null)
    setDeletingId(id)
    try {
      await deleteTemplate(id)
      setTemplatesState((prev) => ({
        key: queryKey,
        items: prev.items.filter((item) => item.id !== id),
        error: null,
      }))
      if (editorState?.mode === 'edit' && editorState.template.id === id) {
        setEditorState(null)
      }
      setConfirmDeleteId(null)
    } catch (err) {
      setActionError(getErrorMessage(err, 'Failed to delete template.'))
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="flex flex-col">
      <div
        className="px-5 py-4 border-b flex flex-wrap items-center justify-between gap-3"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <div>
          <h1
            id={titleId}
            className="text-[17px] font-semibold tracking-[-0.02em]"
            style={{ color: 'var(--te-ink-primary)' }}
          >
            Templates
          </h1>
          <p className="text-[12.5px] mt-0.5" style={{ color: 'var(--te-ink-muted)' }}>
            Manage your personal WhatsApp and Outlook Email templates.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onOpenBulkEmail()}
            className="te-btn te-btn-gradient inline-flex items-center gap-1.5 rounded-lg bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 px-3 py-1.5 text-[12.5px] font-semibold text-white cursor-pointer"
          >
            <SendIcon className="h-3.5 w-3.5" />
            Send Bulk Email
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="te-btn rounded-lg p-1.5 text-[#667085] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
          >
            <CloseIcon className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="p-5 space-y-4">
        {loadError && (
          <div className="flex items-center justify-between gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] text-[#B91C1C]">
            <span>{loadError}</span>
            <button
              type="button"
              onClick={() => setReloadNonce((n) => n + 1)}
              className="inline-flex items-center gap-1 font-semibold underline cursor-pointer"
            >
              <RefreshIcon className="h-3.5 w-3.5" />
              Retry
            </button>
          </div>
        )}

        {actionError && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] text-[#B91C1C]"
          >
            {actionError}
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <TemplateChannelSection
            channel="whatsapp"
            templates={whatsappTemplates}
            isLoading={isLoading}
            editorState={editorState}
            editorName={editorName}
            editorSubject={editorSubject}
            editorBody={editorBody}
            editorError={editorError}
            isSaving={isSaving}
            deletingId={deletingId}
            confirmDeleteId={confirmDeleteId}
            onStartCreate={handleStartCreate}
            onStartEdit={handleStartEdit}
            onCancelEditor={handleCancelEditor}
            onChangeName={(v) => {
              setEditorName(v)
              if (editorError) setEditorError(null)
            }}
            onChangeSubject={setEditorSubject}
            onChangeBody={(v) => {
              setEditorBody(v)
              if (editorError) setEditorError(null)
            }}
            onSaveEditor={() => void handleSaveEditor()}
            onRequestDelete={(id) => {
              setActionError(null)
              setConfirmDeleteId(id)
            }}
            onCancelDelete={() => setConfirmDeleteId(null)}
            onConfirmDelete={(id) => void handleConfirmDelete(id)}
          />

          <TemplateChannelSection
            channel="email"
            templates={emailTemplates}
            isLoading={isLoading}
            editorState={editorState}
            editorName={editorName}
            editorSubject={editorSubject}
            editorBody={editorBody}
            editorError={editorError}
            isSaving={isSaving}
            deletingId={deletingId}
            confirmDeleteId={confirmDeleteId}
            onStartCreate={handleStartCreate}
            onStartEdit={handleStartEdit}
            onCancelEditor={handleCancelEditor}
            onChangeName={(v) => {
              setEditorName(v)
              if (editorError) setEditorError(null)
            }}
            onChangeSubject={setEditorSubject}
            onChangeBody={(v) => {
              setEditorBody(v)
              if (editorError) setEditorError(null)
            }}
            onSaveEditor={() => void handleSaveEditor()}
            onRequestDelete={(id) => {
              setActionError(null)
              setConfirmDeleteId(id)
            }}
            onCancelDelete={() => setConfirmDeleteId(null)}
            onConfirmDelete={(id) => void handleConfirmDelete(id)}
            onOpenBulkWithTemplate={(templateId) => onOpenBulkEmail(templateId)}
          />
        </div>
      </div>
    </div>
  )
}

export function TemplateManagerModal({
  open,
  onClose,
  onOpenBulkEmail,
}: TemplateManagerModalProps) {
  const titleId = useId()

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[860px]"
    >
      <TemplateManagerBody
        titleId={titleId}
        onClose={onClose}
        onOpenBulkEmail={onOpenBulkEmail}
      />
    </ModalDialog>
  )
}

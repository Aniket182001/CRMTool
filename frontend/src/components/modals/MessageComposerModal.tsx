import { type FormEvent, useEffect, useId, useRef, useState } from 'react'
import { createTemplate, listTemplates } from '../../api/templates'
import type { Lead } from '../../types/lead'
import type { MessageTemplate, TemplateChannel } from '../../types/template'
import { getErrorMessage } from '../../utils/errors'
import {
  TEMPLATE_VARIABLES,
  buildOutlookComposeUrl,
  buildWhatsAppUrl,
  interpolateTemplate,
} from '../../utils/messaging'
import { CloseIcon, MailIcon, PlusIcon, WhatsAppIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

export interface MessageSentInfo {
  channel: TemplateChannel
  targetContact: string
  url: string
}

interface MessageComposerModalProps {
  open: boolean
  channel: TemplateChannel
  lead: Lead | null
  targetContact: string
  onClose: () => void
  onSent?: (info: MessageSentInfo) => void
}

function insertTokenAtCursor(
  currentValue: string,
  token: string,
  textarea: HTMLTextAreaElement | null,
): { nextValue: string; nextCursorPos: number } {
  if (!textarea) {
    const separator = currentValue && !currentValue.endsWith(' ') && !currentValue.endsWith('\n') ? ' ' : ''
    const nextValue = `${currentValue}${separator}${token}`
    return { nextValue, nextCursorPos: nextValue.length }
  }

  const start = textarea.selectionStart ?? currentValue.length
  const end = textarea.selectionEnd ?? currentValue.length
  const nextValue = `${currentValue.slice(0, start)}${token}${currentValue.slice(end)}`
  return { nextValue, nextCursorPos: start + token.length }
}

function MessageComposerBody({
  titleId,
  channel,
  lead,
  targetContact,
  onClose,
  onSent,
}: Omit<MessageComposerModalProps, 'open' | 'lead'> & {
  titleId: string
  lead: Lead
}) {
  const isEmail = channel === 'email'
  const leadName = lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name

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

  const queryKey = `${channel}:${reloadNonce}`
  const isLoadingTemplates = templatesState.key !== queryKey
  const templatesError = templatesState.key === queryKey ? templatesState.error : null
  const templates = templatesState.items

  const [selectedTemplateId, setSelectedTemplateId] = useState('')
  const [subject, setSubject] = useState('')
  const [message, setMessage] = useState('')
  const [sendError, setSendError] = useState<string | null>(null)

  const [isCreatingTemplate, setIsCreatingTemplate] = useState(false)
  const [newTemplateName, setNewTemplateName] = useState('')
  const [newTemplateSubject, setNewTemplateSubject] = useState('')
  const [newTemplateBody, setNewTemplateBody] = useState('')
  const [isSavingTemplate, setIsSavingTemplate] = useState(false)
  const [templateSaveError, setTemplateSaveError] = useState<string | null>(null)

  const newBodyRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const controller = new AbortController()

    listTemplates(channel, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setTemplatesState({ key: queryKey, items: res.items, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setTemplatesState((prev) => ({
          key: queryKey,
          items: prev.items,
          error: getErrorMessage(err, 'Unable to load saved templates.'),
        }))
      })

    return () => controller.abort()
  }, [channel, queryKey])

  function applyTemplate(template: MessageTemplate) {
    if (isEmail) {
      setSubject(template.subject ? interpolateTemplate(template.subject, lead) : '')
    }
    setMessage(interpolateTemplate(template.body, lead))
    setSendError(null)
  }

  function handleTemplateChange(nextId: string) {
    setSelectedTemplateId(nextId)
    setSendError(null)
    if (!nextId) {
      return
    }
    const found = templates.find((item) => item.id === nextId)
    if (found) {
      applyTemplate(found)
    }
  }

  function handleInsertVariable(token: string) {
    const textarea = newBodyRef.current
    const { nextValue, nextCursorPos } = insertTokenAtCursor(newTemplateBody, token, textarea)
    setNewTemplateBody(nextValue)
    if (templateSaveError) setTemplateSaveError(null)
    requestAnimationFrame(() => {
      if (newBodyRef.current) {
        newBodyRef.current.focus()
        newBodyRef.current.setSelectionRange(nextCursorPos, nextCursorPos)
      }
    })
  }

  async function handleSaveNewTemplate() {
    if (isSavingTemplate) return
    setTemplateSaveError(null)

    const trimmedName = newTemplateName.trim()
    const trimmedBody = newTemplateBody.trim()
    const trimmedSubject = newTemplateSubject.trim()

    if (!trimmedName) {
      setTemplateSaveError('Template name is required.')
      return
    }
    if (!trimmedBody) {
      setTemplateSaveError('Template body is required.')
      return
    }

    setIsSavingTemplate(true)
    try {
      const created = await createTemplate({
        channel,
        name: trimmedName,
        subject: isEmail ? (trimmedSubject || null) : null,
        body: trimmedBody,
      })

      setTemplatesState((prev) => ({
        key: queryKey,
        items: [created, ...prev.items.filter((item) => item.id !== created.id)],
        error: null,
      }))
      setSelectedTemplateId(created.id)
      applyTemplate(created)
      setIsCreatingTemplate(false)
      setNewTemplateName('')
      setNewTemplateSubject('')
      setNewTemplateBody('')
    } catch (err) {
      setTemplateSaveError(getErrorMessage(err, 'Failed to save template.'))
    } finally {
      setIsSavingTemplate(false)
    }
  }

  function handleSendSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSendError(null)

    const trimmedMessage = message.trim()
    if (!trimmedMessage) {
      setSendError('Please enter a message before sending.')
      return
    }

    const url = isEmail
      ? buildOutlookComposeUrl(targetContact, subject.trim(), trimmedMessage)
      : buildWhatsAppUrl(targetContact, trimmedMessage)

    if (!url) {
      setSendError(
        isEmail
          ? 'Recipient email address is invalid or missing.'
          : 'Recipient phone number is invalid for WhatsApp.',
      )
      return
    }

    window.open(url, '_blank', 'noopener,noreferrer')
    onSent?.({ channel, targetContact, url })
    onClose()
  }

  return (
    <form
      onSubmit={handleSendSubmit}
      aria-labelledby={titleId}
      className="flex flex-col"
    >
      <div
        className="px-5 py-4 border-b flex items-center justify-between gap-3"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <span
            className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border ${
              isEmail
                ? 'bg-[#EFF6FF] border-[#BFDBFE] text-[#0A66FF]'
                : 'bg-[#ECFDF3] border-[#BBF7D0] text-[#15803D]'
            }`}
          >
            {isEmail ? <MailIcon className="h-4 w-4" /> : <WhatsAppIcon className="h-4 w-4" />}
          </span>
          <div className="min-w-0">
            <h1
              id={titleId}
              className="text-[16px] font-semibold tracking-[-0.02em]"
              style={{ color: 'var(--te-ink-primary)' }}
            >
              {isEmail ? 'Send Outlook Email' : 'Send WhatsApp Message'}
            </h1>
            <p className="text-[12px] truncate" style={{ color: 'var(--te-ink-muted)' }}>
              To {leadName} ({targetContact})
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          disabled={isSavingTemplate}
          aria-label="Close modal"
          className="te-btn rounded-lg p-1.5 text-[#667085] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="p-5 space-y-4">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label
              htmlFor="composer-template-select"
              className="text-[12px] font-medium"
              style={{ color: 'var(--te-ink-ui)' }}
            >
              Message Template
            </label>
            <button
              type="button"
              onClick={() => {
                setTemplateSaveError(null)
                setIsCreatingTemplate((prev) => !prev)
              }}
              className="te-btn inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11.5px] font-semibold text-[#0A66FF] border-[#BFDBFE] bg-[#EFF6FF] hover:bg-[#DBEAFE] cursor-pointer"
            >
              <PlusIcon className="h-3 w-3" />
              New Template
            </button>
          </div>

          <select
            id="composer-template-select"
            value={selectedTemplateId}
            onChange={(e) => handleTemplateChange(e.target.value)}
            disabled={isLoadingTemplates}
            className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px] disabled:bg-[#F3F4F6] disabled:text-[#667085]"
            style={{
              borderColor: 'var(--te-border-subtle)',
              color: 'var(--te-ink-ui)',
            }}
          >
            <option value="">
              {isLoadingTemplates ? 'Loading templates...' : 'Custom message (no template)'}
            </option>
            {templates.map((tpl) => (
              <option key={tpl.id} value={tpl.id}>
                {tpl.name}
              </option>
            ))}
          </select>

          {templatesError && (
            <div className="flex items-center justify-between gap-2 rounded-md border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-1.5 text-[11.5px] text-[#B91C1C]">
              <span>{templatesError}</span>
              <button
                type="button"
                onClick={() => setReloadNonce((n) => n + 1)}
                className="font-semibold underline cursor-pointer shrink-0"
              >
                Retry
              </button>
            </div>
          )}
        </div>

        {isCreatingTemplate && (
          <div
            className="rounded-xl border p-3.5 space-y-3"
            style={{
              backgroundColor: 'var(--te-surface-muted)',
              borderColor: 'var(--te-border-subtle)',
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className="text-[12px] font-semibold"
                style={{ color: 'var(--te-ink-primary)' }}
              >
                Create {isEmail ? 'Email' : 'WhatsApp'} Template
              </span>
              <button
                type="button"
                disabled={isSavingTemplate}
                onClick={() => {
                  setIsCreatingTemplate(false)
                  setTemplateSaveError(null)
                }}
                className="text-[11.5px] font-medium hover:underline cursor-pointer"
                style={{ color: 'var(--te-ink-muted)' }}
              >
                Cancel
              </button>
            </div>

            {templateSaveError && (
              <div
                role="status"
                aria-live="polite"
                className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-1.5 text-[12px] text-[#B91C1C]"
              >
                {templateSaveError}
              </div>
            )}

            <div className="space-y-1">
              <label
                htmlFor="new-template-name"
                className="block text-[11.5px] font-medium"
                style={{ color: 'var(--te-ink-secondary)' }}
              >
                Template Name <span className="text-[#DC2626]">*</span>
              </label>
              <input
                id="new-template-name"
                name="template_name"
                type="text"
                value={newTemplateName}
                onChange={(e) => {
                  setNewTemplateName(e.target.value)
                  if (templateSaveError) setTemplateSaveError(null)
                }}
                disabled={isSavingTemplate}
                placeholder={isEmail ? 'e.g., Brochure Mail' : 'e.g., Intro Ping'}
                className="te-input w-full rounded-md border bg-white px-2.5 py-1.5 text-[12.5px]"
                style={{
                  borderColor: 'var(--te-border-subtle)',
                  color: 'var(--te-ink-ui)',
                }}
              />
            </div>

            {isEmail && (
              <div className="space-y-1">
                <label
                  htmlFor="new-template-subject"
                  className="block text-[11.5px] font-medium"
                  style={{ color: 'var(--te-ink-secondary)' }}
                >
                  Subject
                </label>
                <input
                  id="new-template-subject"
                  name="template_subject"
                  type="text"
                  value={newTemplateSubject}
                  onChange={(e) => setNewTemplateSubject(e.target.value)}
                  disabled={isSavingTemplate}
                  placeholder="e.g., Course details for {{first_name}}"
                  className="te-input w-full rounded-md border bg-white px-2.5 py-1.5 text-[12.5px]"
                  style={{
                    borderColor: 'var(--te-border-subtle)',
                    color: 'var(--te-ink-ui)',
                  }}
                />
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="new-template-body"
                className="block text-[11.5px] font-medium"
                style={{ color: 'var(--te-ink-secondary)' }}
              >
                Template Body <span className="text-[#DC2626]">*</span>
              </label>
              <textarea
                ref={newBodyRef}
                id="new-template-body"
                name="template_body"
                rows={3}
                value={newTemplateBody}
                onChange={(e) => {
                  setNewTemplateBody(e.target.value)
                  if (templateSaveError) setTemplateSaveError(null)
                }}
                disabled={isSavingTemplate}
                placeholder="Hi {{first_name}}, thanks for connecting regarding {{course}}."
                className="te-input w-full rounded-md border bg-white px-2.5 py-1.5 text-[12.5px] resize-y"
                style={{
                  borderColor: 'var(--te-border-subtle)',
                  color: 'var(--te-ink-ui)',
                }}
              />
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px]" style={{ color: 'var(--te-ink-muted)' }}>
                  Insert:
                </span>
                {TEMPLATE_VARIABLES.map((variable) => (
                  <button
                    key={variable.token}
                    type="button"
                    disabled={isSavingTemplate}
                    onClick={() => handleInsertVariable(variable.token)}
                    title={`Insert ${variable.label}`}
                    className="te-btn rounded-md border bg-white px-1.5 py-0.5 font-mono text-[11px] hover:bg-[#EFF6FF] hover:border-[#BFDBFE] hover:text-[#0A66FF] cursor-pointer"
                    style={{
                      borderColor: 'var(--te-border-subtle)',
                      color: 'var(--te-ink-secondary)',
                    }}
                  >
                    {variable.token}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex items-center justify-end">
              <button
                type="button"
                disabled={isSavingTemplate}
                onClick={() => void handleSaveNewTemplate()}
                className="te-btn te-btn-gradient rounded-lg px-3 py-1.5 text-[12px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 cursor-pointer"
              >
                {isSavingTemplate ? 'Saving...' : 'Save Template'}
              </button>
            </div>
          </div>
        )}

        {sendError && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] text-[#B91C1C]"
          >
            {sendError}
          </div>
        )}

        {isEmail && (
          <div className="space-y-1.5">
            <label
              htmlFor="composer-subject"
              className="block text-[12px] font-medium"
              style={{ color: 'var(--te-ink-ui)' }}
            >
              Subject
            </label>
            <input
              id="composer-subject"
              name="subject"
              type="text"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder="Enter email subject"
              className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px]"
              style={{
                borderColor: 'var(--te-border-subtle)',
                color: 'var(--te-ink-ui)',
              }}
            />
          </div>
        )}

        <div className="space-y-1.5">
          <label
            htmlFor="composer-message"
            className="block text-[12px] font-medium"
            style={{ color: 'var(--te-ink-ui)' }}
          >
            Message <span className="text-[#DC2626]">*</span>
          </label>
          <textarea
            id="composer-message"
            name="message"
            rows={5}
            value={message}
            onChange={(e) => {
              setMessage(e.target.value)
              if (sendError) setSendError(null)
            }}
            placeholder={
              isEmail
                ? 'Write your email message or select a template above...'
                : 'Write your WhatsApp message or select a template above...'
            }
            className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px] resize-y"
            style={{
              borderColor: 'var(--te-border-subtle)',
              color: 'var(--te-ink-ui)',
            }}
          />
        </div>
      </div>

      <div
        className="px-5 py-3.5 border-t flex items-center justify-end gap-2 bg-white"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <button
          type="button"
          onClick={onClose}
          disabled={isSavingTemplate}
          className="te-btn rounded-lg border px-3.5 py-1.5 text-[13px] font-medium hover:bg-black/[0.03] cursor-pointer"
          style={{
            borderColor: 'var(--te-border-subtle)',
            color: 'var(--te-ink-ui)',
          }}
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isSavingTemplate}
          className={`te-btn inline-flex items-center gap-1.5 rounded-lg px-4 py-1.5 text-[13px] font-semibold text-white disabled:opacity-60 transition-all cursor-pointer ${
            isEmail
              ? 'te-btn-gradient bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95'
              : 'bg-[#16A34A] hover:bg-[#15803D]'
          }`}
        >
          {isEmail ? <MailIcon className="h-3.5 w-3.5" /> : <WhatsAppIcon className="h-3.5 w-3.5" />}
          {isEmail ? 'Open in Outlook' : 'Send via WhatsApp Web'}
        </button>
      </div>
    </form>
  )
}

export function MessageComposerModal(props: MessageComposerModalProps) {
  const titleId = useId()
  const { open, lead, onClose, channel, targetContact, onSent } = props

  return (
    <ModalDialog
      open={open && Boolean(lead)}
      onClose={onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[520px]"
    >
      {lead ? (
        <MessageComposerBody
          key={`${channel}:${lead.id}:${targetContact}`}
          titleId={titleId}
          channel={channel}
          lead={lead}
          targetContact={targetContact}
          onClose={onClose}
          onSent={onSent}
        />
      ) : null}
    </ModalDialog>
  )
}

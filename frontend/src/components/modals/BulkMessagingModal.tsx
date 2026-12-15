import { type ClipboardEvent, type FormEvent, useEffect, useId, useState } from 'react'
import { createEmailList, deleteEmailList, listEmailLists } from '../../api/emailLists'
import { listTemplates } from '../../api/templates'
import type { EmailList } from '../../types/emailList'
import type { MessageTemplate } from '../../types/template'
import { getErrorMessage } from '../../utils/errors'
import {
  type EmailRecipientPlacement,
  buildBulkOutlookComposeUrl,
  mergeUniqueEmails,
  parseBulkEmails,
} from '../../utils/messaging'
import { CloseIcon, MailIcon, PlusIcon, SendIcon, TrashIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

interface BulkMessagingModalProps {
  open: boolean
  initialTemplateId?: string
  onClose: () => void
}

const PLACEMENT_OPTIONS: Array<{ value: EmailRecipientPlacement; label: string }> = [
  { value: 'to', label: 'Recipients (To)' },
  { value: 'cc', label: 'CC' },
  { value: 'bcc', label: 'BCC' },
]

function BulkMessagingBody({
  titleId,
  initialTemplateId,
  onClose,
}: {
  titleId: string
  initialTemplateId?: string
  onClose: () => void
}) {
  const [reloadNonce, setReloadNonce] = useState(0)
  const [dataState, setDataState] = useState<{
    key: string
    emailLists: EmailList[]
    templates: MessageTemplate[]
    error: string | null
  }>({
    key: '',
    emailLists: [],
    templates: [],
    error: null,
  })

  const queryKey = `${initialTemplateId ?? ''}:${reloadNonce}`
  const isLoading = dataState.key !== queryKey
  const loadError = dataState.key === queryKey ? dataState.error : null

  const [rawEmailInput, setRawEmailInput] = useState('')
  const [validEmails, setValidEmails] = useState<string[]>([])
  const [invalidTokens, setInvalidTokens] = useState<string[]>([])

  const [newListName, setNewListName] = useState('')
  const [isSavingList, setIsSavingList] = useState(false)
  const [listActionError, setListActionError] = useState<string | null>(null)
  const [listActionNotice, setListActionNotice] = useState<string | null>(null)
  const [deletingListId, setDeletingListId] = useState<string | null>(null)

  const [placement, setPlacement] = useState<EmailRecipientPlacement>('to')
  const [selectedTemplateId, setSelectedTemplateId] = useState(initialTemplateId ?? '')
  const [subject, setSubject] = useState('')
  const [message, setMessage] = useState('')
  const [sendError, setSendError] = useState<string | null>(null)
  const [openedUrl, setOpenedUrl] = useState<string | null>(null)
  const [copiedLabel, setCopiedLabel] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    Promise.all([
      listEmailLists(controller.signal),
      listTemplates('email', controller.signal),
    ])
      .then(([listsRes, templatesRes]) => {
        if (controller.signal.aborted) return
        setDataState({
          key: queryKey,
          emailLists: listsRes.items,
          templates: templatesRes.items,
          error: null,
        })
        if (initialTemplateId) {
          const match = templatesRes.items.find((t) => t.id === initialTemplateId)
          if (match) {
            setSelectedTemplateId(match.id)
            setSubject(match.subject ?? '')
            setMessage(match.body)
          }
        }
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setDataState((prev) => ({
          key: queryKey,
          emailLists: prev.emailLists,
          templates: prev.templates,
          error: getErrorMessage(err, 'Unable to load saved email lists or templates.'),
        }))
      })

    return () => controller.abort()
  }, [queryKey, initialTemplateId])

  function addParsedEmailsFromText(text: string) {
    const parsed = parseBulkEmails(text)
    if (parsed.valid.length > 0) {
      setValidEmails((prev) => mergeUniqueEmails(prev, parsed.valid))
      setSendError(null)
    }
    setInvalidTokens(parsed.invalid)
    return parsed
  }

  function handleAddEmailsClick() {
    if (!rawEmailInput.trim()) return
    addParsedEmailsFromText(rawEmailInput)
    setRawEmailInput('')
  }

  function handleEmailInputPaste(event: ClipboardEvent<HTMLTextAreaElement>) {
    const pasted = event.clipboardData.getData('text')
    if (!pasted.trim()) return

    const combined = rawEmailInput.trim() ? `${rawEmailInput} ${pasted}` : pasted
    const parsed = parseBulkEmails(combined)
    if (parsed.valid.length > 0) {
      event.preventDefault()
      setValidEmails((prev) => mergeUniqueEmails(prev, parsed.valid))
      setInvalidTokens(parsed.invalid)
      setRawEmailInput('')
      setSendError(null)
    }
  }

  function handleLoadSavedList(list: EmailList) {
    setValidEmails((prev) => mergeUniqueEmails(prev, list.emails))
    setListActionError(null)
    setSendError(null)
    setListActionNotice(`Loaded ${list.emails.length} email(s) from "${list.name}".`)
  }

  async function handleSaveEmailList() {
    if (isSavingList) return
    setListActionError(null)
    setListActionNotice(null)

    const trimmedName = newListName.trim()
    if (!trimmedName) {
      setListActionError('Enter a name for the email list.')
      return
    }
    if (validEmails.length === 0) {
      setListActionError('Add at least one valid email before saving a list.')
      return
    }

    setIsSavingList(true)
    try {
      const created = await createEmailList({
        name: trimmedName,
        emails: validEmails,
      })
      setDataState((prev) => ({
        ...prev,
        emailLists: [created, ...prev.emailLists.filter((item) => item.id !== created.id)],
      }))
      setNewListName('')
      setListActionNotice(`Saved "${created.name}" (${created.emails.length} emails).`)
    } catch (err) {
      setListActionError(getErrorMessage(err, 'Failed to save email list.'))
    } finally {
      setIsSavingList(false)
    }
  }

  async function handleDeleteSavedList(list: EmailList) {
    if (deletingListId) return
    setListActionError(null)
    setListActionNotice(null)
    setDeletingListId(list.id)
    try {
      await deleteEmailList(list.id)
      setDataState((prev) => ({
        ...prev,
        emailLists: prev.emailLists.filter((item) => item.id !== list.id),
      }))
    } catch (err) {
      setListActionError(getErrorMessage(err, 'Failed to delete email list.'))
    } finally {
      setDeletingListId(null)
    }
  }

  function handleTemplateChange(nextId: string) {
    setSelectedTemplateId(nextId)
    setSendError(null)
    if (!nextId) return
    const found = dataState.templates.find((t) => t.id === nextId)
    if (found) {
      setSubject(found.subject ?? '')
      setMessage(found.body)
    }
  }

  async function handleCopyText(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedLabel(label)
      window.setTimeout(() => setCopiedLabel(null), 2000)
    } catch {
      setCopiedLabel(null)
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSendError(null)

    let recipients = validEmails
    if (rawEmailInput.trim()) {
      const parsed = addParsedEmailsFromText(rawEmailInput)
      recipients = mergeUniqueEmails(validEmails, parsed.valid)
      setRawEmailInput('')
    }

    if (recipients.length === 0) {
      setSendError('Add at least one valid recipient email address.')
      return
    }

    const trimmedMessage = message.trim()
    if (!trimmedMessage) {
      setSendError('Please enter a message before opening Outlook.')
      return
    }

    const url = buildBulkOutlookComposeUrl({
      placement,
      emails: recipients,
      subject: subject.trim(),
      body: trimmedMessage,
    })

    if (!url) {
      setSendError('Unable to build Outlook compose URL.')
      return
    }

    window.open(url, '_blank', 'noopener,noreferrer')
    setOpenedUrl(url)
  }

  const isLongUrl = Boolean(openedUrl && openedUrl.length > 1800)

  return (
    <form onSubmit={handleSubmit} aria-labelledby={titleId} className="flex flex-col">
      <div
        className="px-5 py-4 border-b flex items-center justify-between gap-3"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border bg-[#EFF6FF] border-[#BFDBFE] text-[#0A66FF]">
            <MailIcon className="h-4 w-4" />
          </span>
          <div className="min-w-0">
            <h1
              id={titleId}
              className="text-[16px] font-semibold tracking-[-0.02em]"
              style={{ color: 'var(--te-ink-primary)' }}
            >
              Bulk Email Messaging
            </h1>
            <p className="text-[12px] truncate" style={{ color: 'var(--te-ink-muted)' }}>
              Paste emails from Excel/Notepad or load a saved list and open directly in Outlook.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="Close modal"
          className="te-btn rounded-lg p-1.5 text-[#667085] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="p-5 space-y-4">
        {loadError && (
          <div className="flex items-center justify-between gap-2 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]">
            <span>{loadError}</span>
            <button
              type="button"
              onClick={() => setReloadNonce((n) => n + 1)}
              className="font-semibold underline cursor-pointer shrink-0"
            >
              Retry
            </button>
          </div>
        )}

        <div
          className="rounded-xl border p-3.5 space-y-2.5"
          style={{
            backgroundColor: 'var(--te-surface-muted)',
            borderColor: 'var(--te-border-subtle)',
          }}
        >
          <div className="flex items-center justify-between gap-2">
            <span
              className="text-[11.5px] font-semibold uppercase tracking-[0.05em]"
              style={{ color: 'var(--te-ink-muted)' }}
            >
              Saved Email Lists
            </span>
            {isLoading && (
              <span className="text-[11px]" style={{ color: 'var(--te-ink-muted)' }}>
                Loading...
              </span>
            )}
          </div>

          {dataState.emailLists.length === 0 ? (
            <p className="text-[12px]" style={{ color: 'var(--te-ink-muted)' }}>
              {isLoading
                ? 'Fetching your saved email lists...'
                : 'No saved email lists yet. Add emails below and save them as a reusable list.'}
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {dataState.emailLists.map((list) => (
                <div
                  key={list.id}
                  className="inline-flex items-center rounded-lg border bg-white overflow-hidden"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                >
                  <button
                    type="button"
                    onClick={() => handleLoadSavedList(list)}
                    title={`Append ${list.emails.length} email(s) from ${list.name}`}
                    className="te-btn inline-flex items-center gap-1 px-2.5 py-1 text-[12px] font-medium text-[#0A66FF] hover:bg-[#EFF6FF] cursor-pointer"
                  >
                    <PlusIcon className="h-3 w-3 shrink-0" />
                    <span>{list.name}</span>
                    <span className="text-[11px] tabular-nums" style={{ color: 'var(--te-ink-muted)' }}>
                      ({list.emails.length})
                    </span>
                  </button>
                  <button
                    type="button"
                    disabled={deletingListId === list.id}
                    onClick={() => void handleDeleteSavedList(list)}
                    aria-label={`Delete saved list ${list.name}`}
                    title={`Delete ${list.name}`}
                    className="te-btn border-l px-1.5 py-1 text-[#667085] hover:bg-[#FEF2F2] hover:text-[#B91C1C] disabled:opacity-50 cursor-pointer"
                    style={{ borderColor: 'var(--te-border-subtle)' }}
                  >
                    <TrashIcon className="h-3 w-3" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {listActionError && (
            <div className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-1.5 text-[11.5px] text-[#B91C1C]">
              {listActionError}
            </div>
          )}
          {listActionNotice && (
            <div className="rounded-md border border-[#BBF7D0] bg-[#ECFDF3] px-2.5 py-1.5 text-[11.5px] text-[#166534]">
              {listActionNotice}
            </div>
          )}
        </div>

        <div className="space-y-2">
          <label
            htmlFor="bulk-email-input"
            className="block text-[12px] font-medium"
            style={{ color: 'var(--te-ink-ui)' }}
          >
            Paste or Enter Emails (space, tab, comma, or newline separated)
          </label>
          <div className="flex flex-col sm:flex-row gap-2 items-stretch sm:items-start">
            <textarea
              id="bulk-email-input"
              rows={2}
              value={rawEmailInput}
              onChange={(e) => setRawEmailInput(e.target.value)}
              onPaste={handleEmailInputPaste}
              placeholder="Paste from Excel or Notepad, e.g., ananya@example.com, vikram@example.com"
              className="te-input flex-1 rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[12.5px] resize-y"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            />
            <button
              type="button"
              onClick={handleAddEmailsClick}
              disabled={!rawEmailInput.trim()}
              className="te-btn rounded-lg border px-3 py-2 text-[12.5px] font-semibold bg-white hover:bg-black/[0.03] disabled:opacity-50 shrink-0 cursor-pointer"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            >
              Add Emails
            </button>
          </div>

          {invalidTokens.length > 0 && (
            <div
              role="status"
              aria-live="polite"
              className="rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-3 py-1.5 text-[11.5px] text-[#92400E]"
            >
              Ignored invalid email token(s): {invalidTokens.join(', ')}
            </div>
          )}

          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12px] font-medium" style={{ color: 'var(--te-ink-secondary)' }}>
                Selected Recipients ({validEmails.length})
              </span>
              {validEmails.length > 0 && (
                <button
                  type="button"
                  onClick={() => setValidEmails([])}
                  className="text-[11.5px] font-medium text-[#B91C1C] hover:underline cursor-pointer"
                >
                  Clear all
                </button>
              )}
            </div>

            {validEmails.length > 0 && (
              <div
                className="max-h-[112px] overflow-y-auto rounded-lg border bg-[#FCFCFC] p-2 flex flex-wrap gap-1.5"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                {validEmails.map((email) => (
                  <span
                    key={email}
                    className="inline-flex items-center gap-1 rounded-full border border-[#BFDBFE] bg-[#EFF6FF] pl-2.5 pr-1.5 py-0.5 text-[11.5px] font-medium text-[#0A66FF]"
                  >
                    <span>{email}</span>
                    <button
                      type="button"
                      aria-label={`Remove ${email}`}
                      onClick={() =>
                        setValidEmails((prev) => prev.filter((item) => item !== email))
                      }
                      className="rounded-full p-0.5 hover:bg-[#DBEAFE] cursor-pointer"
                    >
                      <CloseIcon className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 pt-1">
            <input
              id="save-email-list-name"
              type="text"
              value={newListName}
              onChange={(e) => {
                setNewListName(e.target.value)
                if (listActionError) setListActionError(null)
              }}
              disabled={isSavingList}
              placeholder="Save current recipients as Email List (e.g., MBA Prospects)"
              className="te-input flex-1 rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[12.5px]"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            />
            <button
              type="button"
              onClick={() => void handleSaveEmailList()}
              disabled={isSavingList || validEmails.length === 0 || !newListName.trim()}
              className="te-btn rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] hover:bg-[#DBEAFE] px-3 py-1.5 text-[12px] font-semibold text-[#0A66FF] disabled:opacity-50 shrink-0 cursor-pointer"
            >
              {isSavingList ? 'Saving...' : 'Save as Email List'}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
          <div className="space-y-1.5">
            <span className="block text-[12px] font-medium" style={{ color: 'var(--te-ink-ui)' }}>
              Put emails in
            </span>
            <div
              role="radiogroup"
              aria-label="Put emails in"
              className="grid grid-cols-3 rounded-lg border bg-[#FCFCFC] p-0.5"
              style={{ borderColor: 'var(--te-border-subtle)' }}
            >
              {PLACEMENT_OPTIONS.map((opt) => {
                const active = placement === opt.value
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setPlacement(opt.value)}
                    className={`te-btn rounded-md py-1.5 px-2 text-[12px] font-semibold transition-all cursor-pointer ${
                      active
                        ? 'bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)]'
                        : ''
                    }`}
                    style={
                      active
                        ? undefined
                        : { color: 'var(--te-ink-secondary)' }
                    }
                  >
                    {opt.label}
                  </button>
                )
              })}
            </div>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="bulk-template-select"
              className="block text-[12px] font-medium"
              style={{ color: 'var(--te-ink-ui)' }}
            >
              Email Template (optional)
            </label>
            <select
              id="bulk-template-select"
              value={selectedTemplateId}
              onChange={(e) => handleTemplateChange(e.target.value)}
              disabled={isLoading}
              className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[12.5px]"
              style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
            >
              <option value="">
                {isLoading ? 'Loading templates...' : 'Custom message (no template)'}
              </option>
              {dataState.templates.map((tpl) => (
                <option key={tpl.id} value={tpl.id}>
                  {tpl.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="bulk-email-subject"
            className="block text-[12px] font-medium"
            style={{ color: 'var(--te-ink-ui)' }}
          >
            Subject
          </label>
          <input
            id="bulk-email-subject"
            type="text"
            value={subject}
            onChange={(e) => setSubject(e.target.value)}
            placeholder="Enter email subject"
            className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px]"
            style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
          />
        </div>

        <div className="space-y-1.5">
          <label
            htmlFor="bulk-email-message"
            className="block text-[12px] font-medium"
            style={{ color: 'var(--te-ink-ui)' }}
          >
            Message <span className="text-[#DC2626]">*</span>
          </label>
          <textarea
            id="bulk-email-message"
            rows={4}
            value={message}
            onChange={(e) => {
              setMessage(e.target.value)
              if (sendError) setSendError(null)
            }}
            placeholder="Write your bulk email message or pick an Email Template above..."
            className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px] resize-y"
            style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
          />
        </div>

        {sendError && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] text-[#B91C1C]"
          >
            {sendError}
          </div>
        )}

        {openedUrl && (
          <div
            role="status"
            aria-live="polite"
            className={`rounded-lg border px-3.5 py-2.5 text-[12px] space-y-2 ${
              isLongUrl
                ? 'border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]'
                : 'border-[#BBF7D0] bg-[#ECFDF3] text-[#166534]'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {isLongUrl
                  ? 'Opened Outlook compose. Because this recipient list/message creates a long URL, copy emails or message below if Outlook truncates fields.'
                  : 'Opened Outlook Web compose in a new tab.'}
              </span>
              {copiedLabel && <span className="font-semibold">Copied {copiedLabel}!</span>}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCopyText(validEmails.join(', '), 'emails')}
                className="te-btn rounded border bg-white px-2 py-0.5 text-[11.5px] font-medium text-[#16181D] cursor-pointer"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                Copy Emails
              </button>
              <button
                type="button"
                onClick={() => void handleCopyText(message.trim(), 'message')}
                className="te-btn rounded border bg-white px-2 py-0.5 text-[11.5px] font-medium text-[#16181D] cursor-pointer"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                Copy Message
              </button>
            </div>
          </div>
        )}
      </div>

      <div
        className="px-5 py-3.5 border-t flex items-center justify-end gap-2 bg-white"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <button
          type="button"
          onClick={onClose}
          className="te-btn rounded-lg border px-3.5 py-1.5 text-[13px] font-medium hover:bg-black/[0.03] cursor-pointer"
          style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
        >
          Close
        </button>
        <button
          type="submit"
          className="te-btn te-btn-gradient inline-flex items-center gap-1.5 rounded-lg bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 px-4 py-1.5 text-[13px] font-semibold text-white cursor-pointer"
        >
          <SendIcon className="h-3.5 w-3.5" />
          Open in Outlook
        </button>
      </div>
    </form>
  )
}

export function BulkMessagingModal({
  open,
  initialTemplateId,
  onClose,
}: BulkMessagingModalProps) {
  const titleId = useId()

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[780px]"
    >
      <BulkMessagingBody
        key={initialTemplateId ?? 'default'}
        titleId={titleId}
        initialTemplateId={initialTemplateId}
        onClose={onClose}
      />
    </ModalDialog>
  )
}

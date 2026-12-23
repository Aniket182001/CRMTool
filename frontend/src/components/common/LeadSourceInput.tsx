import { useId, useMemo, useRef, useState } from 'react'
import { LEAD_SOURCE_SUGGESTIONS } from '../../types/lead'
import { ChevronDownIcon, CloseIcon, PlusIcon } from './Icons'

interface LeadSourceInputProps {
  id: string
  name?: string
  value: string
  onChange: (next: string) => void
  suggestions?: string[]
  disabled?: boolean
  placeholder?: string
  inputClassName?: string
  maxLength?: number
}

type SourceOption =
  | { kind: 'existing'; value: string }
  | { kind: 'custom'; value: string }

/**
 * Searchable Lead Source dropdown with curated presets, previously saved system sources,
 * and an option to enter a custom source when not in the list.
 */
export function LeadSourceInput({
  id,
  name = 'source_project',
  value,
  onChange,
  suggestions = [],
  disabled = false,
  placeholder = 'Select or enter lead source',
  inputClassName = 'te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]',
  maxLength = 100,
}: LeadSourceInputProps) {
  const listboxId = useId()
  const inputRef = useRef<HTMLInputElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [highlightedIndex, setHighlightedIndex] = useState(-1)

  const trimmedQuery = value.trim()
  const normalizedQuery = trimmedQuery.replace(/\s+/g, ' ').toLowerCase()

  const { filteredOptions, exactMatch } = useMemo(() => {
    const seen = new Set<string>()
    const allKnown: string[] = []

    const pushUnique = (raw: string) => {
      const clean = raw.trim()
      if (!clean) return
      const key = clean.replace(/\s+/g, ' ').toLowerCase()
      if (seen.has(key)) return
      seen.add(key)
      allKnown.push(clean)
    }

    for (const preset of LEAD_SOURCE_SUGGESTIONS) {
      pushUnique(preset)
    }
    for (const existing of suggestions) {
      pushUnique(existing)
    }

    let matchedCanonical: string | null = null
    const opts: SourceOption[] = []
    for (const item of allKnown) {
      const key = item.replace(/\s+/g, ' ').toLowerCase()
      if (normalizedQuery && key === normalizedQuery) {
        matchedCanonical = item
      }
      if (!normalizedQuery || key.includes(normalizedQuery)) {
        opts.push({ kind: 'existing', value: item })
      }
    }

    if (trimmedQuery && !matchedCanonical) {
      opts.push({ kind: 'custom', value: trimmedQuery })
    }

    return { filteredOptions: opts, exactMatch: matchedCanonical }
  }, [normalizedQuery, suggestions, trimmedQuery])

  const showMenu = isOpen && !disabled && filteredOptions.length > 0
  const activeIndex =
    showMenu &&
    highlightedIndex >= 0 &&
    highlightedIndex < filteredOptions.length
      ? highlightedIndex
      : -1

  function commitSelection(nextValue: string) {
    onChange(nextValue)
    setIsOpen(false)
    setHighlightedIndex(-1)
  }

  return (
    <div className="relative">
      <div className="relative flex items-center">
        <input
          ref={inputRef}
          id={id}
          name={name}
          type="text"
          value={value}
          maxLength={maxLength}
          placeholder={placeholder}
          disabled={disabled}
          autoComplete="off"
          role="combobox"
          aria-expanded={showMenu}
          aria-controls={showMenu ? listboxId : undefined}
          aria-autocomplete="list"
          aria-activedescendant={
            activeIndex >= 0 ? `${listboxId}-opt-${activeIndex}` : undefined
          }
          onFocus={() => setIsOpen(true)}
          onBlur={() => {
            if (exactMatch && exactMatch !== value) {
              onChange(exactMatch)
            }
            setIsOpen(false)
            setHighlightedIndex(-1)
          }}
          onChange={(e) => {
            onChange(e.target.value)
            setIsOpen(true)
            setHighlightedIndex(0)
          }}
          onKeyDown={(e) => {
            if (!showMenu && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
              setIsOpen(true)
              setHighlightedIndex(0)
              return
            }
            if (!showMenu) return

            if (e.key === 'Escape') {
              e.preventDefault()
              e.stopPropagation()
              setIsOpen(false)
              setHighlightedIndex(-1)
            } else if (e.key === 'ArrowDown') {
              e.preventDefault()
              setHighlightedIndex((prev) => (prev + 1) % filteredOptions.length)
            } else if (e.key === 'ArrowUp') {
              e.preventDefault()
              setHighlightedIndex((prev) =>
                prev <= 0 ? filteredOptions.length - 1 : prev - 1,
              )
            } else if (
              e.key === 'Enter' &&
              activeIndex >= 0 &&
              filteredOptions[activeIndex]
            ) {
              e.preventDefault()
              commitSelection(filteredOptions[activeIndex].value)
            }
          }}
          className={`${inputClassName} ${value && !disabled ? 'pr-14' : 'pr-8'}`}
          style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
        />

        <div className="absolute right-1.5 flex items-center gap-0.5">
          {value && !disabled && (
            <button
              type="button"
              onMouseDown={(e) => {
                e.preventDefault()
                onChange('')
                setIsOpen(true)
                setHighlightedIndex(-1)
                inputRef.current?.focus()
              }}
              aria-label="Clear lead source"
              title="Clear lead source"
              className="rounded p-1 text-[#6B7280] hover:text-[#111827] cursor-pointer"
            >
              <CloseIcon className="h-3 w-3" />
            </button>
          )}
          <button
            type="button"
            disabled={disabled}
            tabIndex={-1}
            aria-label={showMenu ? 'Hide lead source options' : 'Show lead source options'}
            onMouseDown={(e) => {
              e.preventDefault()
              if (disabled) return
              setIsOpen((prev) => !prev)
              inputRef.current?.focus()
            }}
            className="rounded p-1 text-[#6B7280] hover:text-[#111827] disabled:opacity-40 cursor-pointer"
          >
            <ChevronDownIcon
              className={`h-3.5 w-3.5 transition-transform duration-150 ${
                showMenu ? 'rotate-180' : ''
              }`}
            />
          </button>
        </div>
      </div>

      {showMenu && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label="Lead source options"
          className="te-menu-surface absolute left-0 right-0 top-full z-30 mt-1 max-h-48 overflow-y-auto rounded-lg border border-[#E5E7EB] bg-white py-1 shadow-lg"
        >
          {filteredOptions.map((opt, idx) => {
            const isSelected =
              opt.kind === 'existing' &&
              opt.value.replace(/\s+/g, ' ').toLowerCase() === normalizedQuery
            const isActive = idx === activeIndex
            return (
              <li
                key={`${opt.kind}-${opt.value}`}
                id={`${listboxId}-opt-${idx}`}
                role="option"
                aria-selected={isSelected}
              >
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault()
                    commitSelection(opt.value)
                  }}
                  className={`w-full px-3 py-1.5 text-left text-[12.5px] transition-colors cursor-pointer flex items-center gap-1.5 ${
                    opt.kind === 'custom'
                      ? 'text-[#0A66FF] font-semibold bg-[#EFF6FF]/60 hover:bg-[#EFF6FF]'
                      : isActive || isSelected
                        ? 'bg-[#EFF6FF] text-[#0A66FF] font-medium'
                        : 'text-[#111827] hover:bg-[#F8FAFC]'
                  }`}
                >
                  {opt.kind === 'custom' ? (
                    <>
                      <PlusIcon className="h-3.5 w-3.5 shrink-0" />
                      <span>Use &quot;{opt.value}&quot;</span>
                    </>
                  ) : (
                    <span>{opt.value}</span>
                  )}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

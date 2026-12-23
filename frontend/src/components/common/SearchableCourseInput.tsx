import { useId, useMemo, useRef, useState } from 'react'
import { addCourseToCatalog } from '../../api/leads'
import { findMatchingCatalogCourse } from '../../utils/diff'
import { getErrorMessage } from '../../utils/errors'
import { ChevronDownIcon, CloseIcon, PlusIcon } from './Icons'

interface SearchableCourseInputProps {
  id: string
  name?: string
  value: string
  onChange: (next: string) => void
  courses: string[]
  preservedCourse?: string | null
  canAddCourse?: boolean
  onCourseAdded?: (createdName: string) => void
  disabled?: boolean
  placeholder?: string
  inputClassName?: string
  maxLength?: number
}

type DropdownOption =
  | { kind: 'existing'; value: string; isPreserved?: boolean }
  | { kind: 'add'; value: string }

/**
 * Searchable shared-catalogue Course Name selector.
 * Admins may add unique courses to the system-wide catalogue; regular users may select existing courses only.
 */
export function SearchableCourseInput({
  id,
  name = 'course',
  value,
  onChange,
  courses,
  preservedCourse = null,
  canAddCourse = false,
  onCourseAdded,
  disabled = false,
  placeholder = 'Search or select course name',
  inputClassName = 'te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]',
  maxLength = 100,
}: SearchableCourseInputProps) {
  const listboxId = useId()
  const inputRef = useRef<HTMLInputElement>(null)
  const [isOpen, setIsOpen] = useState(false)
  const [highlightedIndex, setHighlightedIndex] = useState(-1)
  const [isAdding, setIsAdding] = useState(false)
  const [addError, setAddError] = useState<string | null>(null)

  const collapsedQuery = value.trim().replace(/\s+/g, ' ')
  const normalizedQuery = collapsedQuery.toLowerCase()

  const exactMatch = useMemo(
    () => findMatchingCatalogCourse(value, courses, preservedCourse),
    [courses, preservedCourse, value],
  )

  const options = useMemo<DropdownOption[]>(() => {
    const seen = new Set<string>()
    const merged: DropdownOption[] = []

    const addOption = (raw: string, isPreserved = false) => {
      const clean = raw.trim()
      if (!clean) return
      const key = clean.replace(/\s+/g, ' ').toLowerCase()
      if (seen.has(key)) return
      if (!normalizedQuery || key.includes(normalizedQuery)) {
        seen.add(key)
        merged.push({ kind: 'existing', value: clean, isPreserved })
      }
    }

    for (const item of courses) {
      addOption(item, false)
    }
    if (preservedCourse) {
      addOption(preservedCourse, true)
    }

    if (canAddCourse && collapsedQuery && !exactMatch) {
      merged.push({ kind: 'add', value: collapsedQuery })
    }
    return merged
  }, [canAddCourse, collapsedQuery, courses, exactMatch, normalizedQuery, preservedCourse])

  const showMenu = isOpen && !disabled
  const activeIndex =
    showMenu && options.length > 0 && highlightedIndex >= 0 && highlightedIndex < options.length
      ? highlightedIndex
      : -1

  function commitExisting(nextValue: string) {
    setAddError(null)
    onChange(nextValue)
    setIsOpen(false)
    setHighlightedIndex(-1)
  }

  async function handleAddCourse(candidateName: string) {
    const clean = candidateName.trim().replace(/\s+/g, ' ')
    if (!clean || !canAddCourse || isAdding) return

    const existing = findMatchingCatalogCourse(clean, courses, preservedCourse)
    if (existing) {
      commitExisting(existing)
      return
    }

    setAddError(null)
    setIsAdding(true)
    try {
      const created = await addCourseToCatalog(clean)
      onCourseAdded?.(created.name)
      onChange(created.name)
      setIsOpen(false)
      setHighlightedIndex(-1)
    } catch (err) {
      setAddError(getErrorMessage(err, 'Failed to add course to shared catalogue.'))
    } finally {
      setIsAdding(false)
    }
  }

  return (
    <div className="space-y-1">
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
            disabled={disabled || isAdding}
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
              setAddError(null)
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
                if (options.length > 0) {
                  setHighlightedIndex((prev) => (prev + 1) % options.length)
                }
              } else if (e.key === 'ArrowUp') {
                e.preventDefault()
                if (options.length > 0) {
                  setHighlightedIndex((prev) => (prev <= 0 ? options.length - 1 : prev - 1))
                }
              } else if (e.key === 'Enter' && activeIndex >= 0 && options[activeIndex]) {
                e.preventDefault()
                const selected = options[activeIndex]
                if (selected.kind === 'add') {
                  void handleAddCourse(selected.value)
                } else {
                  commitExisting(selected.value)
                }
              }
            }}
            className={`${inputClassName} ${value && !disabled ? 'pr-14' : 'pr-8'}`}
            style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
          />

          <div className="absolute right-1.5 flex items-center gap-0.5">
            {value && !disabled && !isAdding && (
              <button
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault()
                  setAddError(null)
                  onChange('')
                  setIsOpen(true)
                  setHighlightedIndex(-1)
                  inputRef.current?.focus()
                }}
                aria-label="Clear course selection"
                title="Clear course"
                className="rounded p-1 text-[#6B7280] hover:text-[#111827] cursor-pointer"
              >
                <CloseIcon className="h-3 w-3" />
              </button>
            )}
            <button
              type="button"
              disabled={disabled || isAdding}
              tabIndex={-1}
              aria-label={showMenu ? 'Hide course options' : 'Show course options'}
              onMouseDown={(e) => {
                e.preventDefault()
                if (disabled || isAdding) return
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
            aria-label="Shared course catalogue"
            className="te-menu-surface absolute left-0 right-0 top-full z-30 mt-1 max-h-48 overflow-y-auto rounded-lg border border-[#E5E7EB] bg-white py-1 shadow-lg"
          >
            {options.length === 0 ? (
              <li className="px-3 py-2 text-[12px] text-[#6B7280]">
                {collapsedQuery
                  ? canAddCourse
                    ? 'No matching course found.'
                    : 'No matching course found. Only admins can add new courses.'
                  : 'Type to search courses.'}
              </li>
            ) : (
              options.map((opt, idx) => {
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
                      disabled={isAdding}
                      onMouseDown={(e) => {
                        e.preventDefault()
                        if (opt.kind === 'add') {
                          void handleAddCourse(opt.value)
                        } else {
                          commitExisting(opt.value)
                        }
                      }}
                      className={`w-full px-3 py-1.5 text-left text-[12.5px] transition-colors cursor-pointer flex items-center gap-1.5 ${
                        opt.kind === 'add'
                          ? 'text-[#0A66FF] font-semibold bg-[#EFF6FF]/60 hover:bg-[#EFF6FF]'
                          : isActive || isSelected
                            ? 'bg-[#EFF6FF] text-[#0A66FF] font-medium'
                            : 'text-[#111827] hover:bg-[#F8FAFC]'
                      }`}
                    >
                      {opt.kind === 'add' ? (
                        <>
                          <PlusIcon className="h-3.5 w-3.5 shrink-0" />
                          <span>
                            {isAdding
                              ? `Adding "${opt.value}"...`
                              : `Add "${opt.value}" to course list`}
                          </span>
                        </>
                      ) : (
                        <span>
                          {opt.value}
                          {opt.isPreserved ? ' (current lead value)' : ''}
                        </span>
                      )}
                    </button>
                  </li>
                )
              })
            )}
          </ul>
        )}
      </div>

      {addError && (
        <p role="alert" className="text-[11.5px] text-[#B91C1C]">
          {addError}
        </p>
      )}
    </div>
  )
}

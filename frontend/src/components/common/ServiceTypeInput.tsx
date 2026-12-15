import { useId, useState } from 'react'

interface ServiceTypeInputProps {
  id: string
  name?: string
  value: string
  onChange: (next: string) => void
  suggestions: string[]
  disabled?: boolean
  placeholder?: string
  inputClassName?: string
}

/**
 * Editable combobox input allowing users to pick an existing service type
 * or manually type a custom service name.
 */
export function ServiceTypeInput({
  id,
  name = 'service_type',
  value,
  onChange,
  suggestions,
  disabled = false,
  placeholder = 'Type or select service name',
  inputClassName = 'te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]',
}: ServiceTypeInputProps) {
  const [isOpen, setIsOpen] = useState(false)
  const listboxId = useId()

  const query = value.trim().toLowerCase()
  const filtered = suggestions.filter((item) => {
    if (!query) return true
    return item.toLowerCase().includes(query) && item.toLowerCase() !== query
  })

  const showMenu = isOpen && !disabled && filtered.length > 0

  return (
    <div className="relative">
      <input
        id={id}
        name={name}
        type="text"
        value={value}
        placeholder={placeholder}
        disabled={disabled}
        autoComplete="off"
        role="combobox"
        aria-expanded={showMenu}
        aria-controls={showMenu ? listboxId : undefined}
        aria-autocomplete="list"
        onFocus={() => setIsOpen(true)}
        onBlur={() => setIsOpen(false)}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && isOpen) {
            e.stopPropagation()
            setIsOpen(false)
          }
        }}
        onChange={(e) => {
          onChange(e.target.value)
          setIsOpen(true)
        }}
        className={inputClassName}
        style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
      />

      {showMenu && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label="Existing service types"
          className="absolute left-0 right-0 top-full z-20 mt-1 max-h-40 overflow-y-auto rounded-lg border bg-white py-1 shadow-md"
          style={{ borderColor: 'var(--te-border-subtle)' }}
        >
          {filtered.map((item) => (
            <li key={item} role="option" aria-selected={item === value}>
              <button
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault()
                  onChange(item)
                  setIsOpen(false)
                }}
                className="w-full px-3 py-1.5 text-left text-[12.5px] hover:bg-[#EFF6FF] hover:text-[#0A66FF] cursor-pointer"
                style={{ color: 'var(--te-ink-ui)' }}
              >
                {item}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

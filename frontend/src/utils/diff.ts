import type { Lead, LeadOccupation, LeadUpdate } from '../types/lead'

export function isStudentOccupation(occupation: LeadOccupation | '' | null | undefined): boolean {
  return occupation === 'Student'
}

export function isWorkOccupation(occupation: LeadOccupation | '' | null | undefined): boolean {
  return occupation === 'Working Professional' || occupation === 'Self-Employed'
}

export function getCompanyFieldLabel(occupation: LeadOccupation | '' | null | undefined): string {
  if (occupation === 'Working Professional') return 'Company Name'
  if (occupation === 'Self-Employed') return 'Business / Company Name'
  return 'Univ/Inst'
}

export function isLegacyServiceType(value: string | null | undefined): boolean {
  const trimmed = value?.trim() ?? ''
  return Boolean(trimmed && trimmed !== 'Training' && trimmed !== 'Corporate')
}

export function normalizeCourseKey(raw: string): string {
  return raw.trim().replace(/\s+/g, ' ').toLowerCase()
}

export function findMatchingCatalogCourse(
  raw: string,
  courses: string[],
  preservedCourse?: string | null,
): string | null {
  const key = normalizeCourseKey(raw)
  if (!key) return null
  for (const item of courses) {
    if (normalizeCourseKey(item) === key) {
      return item
    }
  }
  if (preservedCourse && normalizeCourseKey(preservedCourse) === key) {
    return preservedCourse
  }
  return null
}

export function getLeadDegreeFieldDisplay(
  lead: Pick<Lead, 'degree_field' | 'course' | 'specialization' | 'service_type'>,
): string {
  const direct = lead.degree_field?.trim()
  if (direct) return direct
  if (lead.service_type === 'Training') {
    return lead.specialization?.trim() ?? ''
  }
  return [lead.course?.trim(), lead.specialization?.trim()]
    .filter((part): part is string => Boolean(part))
    .join(' - ')
}

const OPTIONAL_TEXT_FIELDS = [
  'last_name',
  'email',
  'occupation',
  'company_institute',
  'course',
  'specialization',
  'degree_field',
  'role',
  'service_type',
  'service_name',
  'source_project',
  'country',
  'state',
  'city',
  'postal_code',
  'address',
  'notes',
] as const

export interface LeadDraftShape extends Omit<Partial<LeadUpdate>, 'occupation'> {
  occupation?: LeadOccupation | '' | null
}

export function buildLeadUpdateDiff(
  original: Lead,
  draft: LeadDraftShape,
  isAdmin: boolean,
): LeadUpdate {
  const diff: LeadUpdate = {}

  if (draft.first_name !== undefined) {
    const nextFirst = draft.first_name.trim()
    if (nextFirst && nextFirst !== original.first_name) {
      diff.first_name = nextFirst
    }
  }

  if (draft.status !== undefined && draft.status !== original.status) {
    diff.status = draft.status
  }

  if (draft.next_follow_up !== undefined && draft.next_follow_up !== original.next_follow_up) {
    diff.next_follow_up = draft.next_follow_up
  }

  for (const field of OPTIONAL_TEXT_FIELDS) {
    if (draft[field] === undefined) continue
    const raw = draft[field]
    const normalized = typeof raw === 'string' && raw.trim() === '' ? null : (raw?.trim() ?? null)
    const origNormalized = original[field] ?? null
    if (normalized !== origNormalized) {
      if (field === 'occupation') {
        diff.occupation = normalized as LeadOccupation | null
      } else {
        diff[field] = normalized
      }
    }
  }

  if (isAdmin) {
    if (draft.phone_1 !== undefined) {
      const nextPhone1 = draft.phone_1.trim()
      if (nextPhone1 && nextPhone1 !== original.phone_1) {
        diff.phone_1 = nextPhone1
      }
    }
    if (draft.phone_2 !== undefined) {
      const nextPhone2 =
        typeof draft.phone_2 === 'string' && draft.phone_2.trim() === ''
          ? null
          : (draft.phone_2?.trim() ?? null)
      if (nextPhone2 !== (original.phone_2 ?? null)) {
        diff.phone_2 = nextPhone2
      }
    }
  }

  return diff
}

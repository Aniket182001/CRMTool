import type { UserMeResponse } from '../types/auth'

const ALLOWED_IMAGE_MIME_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/webp',
  'image/gif',
])
const MAX_RAW_FILE_BYTES = 8 * 1024 * 1024 // 8 MB input guard before client compression
const TARGET_MAX_DIMENSION = 256

export function getUserInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'U'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
}

export function getEffectiveAvatarUrl(
  user: Pick<UserMeResponse, 'avatar_url' | 'system_icon_url'> | null | undefined,
): string | null {
  return user?.avatar_url || user?.system_icon_url || null
}

function readBlobAsDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        resolve(reader.result)
      } else {
        reject(new Error('Could not read selected image file.'))
      }
    }
    reader.onerror = () => reject(new Error('Could not read selected image file.'))
    reader.readAsDataURL(blob)
  })
}

function loadImageElement(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('Invalid or unsupported image file.'))
    img.src = src
  })
}

export async function processAvatarFile(file: File): Promise<string> {
  if (!ALLOWED_IMAGE_MIME_TYPES.has(file.type)) {
    throw new Error('Please choose a PNG, JPEG, WebP, or GIF image.')
  }
  if (file.size === 0 || file.size > MAX_RAW_FILE_BYTES) {
    throw new Error('Image file must be smaller than 8 MB.')
  }

  const rawDataUrl = await readBlobAsDataUrl(file)
  const img = await loadImageElement(rawDataUrl)
  const width = img.naturalWidth || img.width
  const height = img.naturalHeight || img.height
  if (!width || !height) {
    throw new Error('Could not read image dimensions.')
  }

  const scale = Math.min(1, TARGET_MAX_DIMENSION / Math.max(width, height))
  const targetWidth = Math.max(1, Math.round(width * scale))
  const targetHeight = Math.max(1, Math.round(height * scale))

  const canvas = document.createElement('canvas')
  canvas.width = targetWidth
  canvas.height = targetHeight
  const ctx = canvas.getContext('2d')
  if (!ctx) {
    throw new Error('Unable to process image in this browser.')
  }

  ctx.clearRect(0, 0, targetWidth, targetHeight)
  ctx.drawImage(img, 0, 0, targetWidth, targetHeight)

  // Prefer PNG for crisp transparent logos/icons when compact; otherwise JPEG fallback
  const pngUrl = canvas.toDataURL('image/png')
  if (pngUrl.length <= 450_000) {
    return pngUrl
  }
  const jpegUrl = canvas.toDataURL('image/jpeg', 0.88)
  if (jpegUrl.length <= 650_000) {
    return jpegUrl
  }
  return canvas.toDataURL('image/jpeg', 0.72)
}

import { api } from '@/lib/api'
import { billFile } from '@/lib/bill-upload'

// WEB-106: site photos added to a piece of work from the dashboard: the same rows a WhatsApp site photo makes (WA-317), so
// they show in the Site log, Places, the reports, the client's page and the handover pack. One photo per request (nginx's
// 1 MB body), shrunk first. The server names a photo by its contents, so sending it again never adds it twice.

export const PHOTO_ACCEPT = 'image/*'
/** The most photos picked at once. */
export const MAX_PHOTOS = 20

/** Puts the photos on the work, one by one. `failed`: the ones that did not go, with the first reason. */
export async function addWorkPhotos(activityId: string, files: File[], onSent?: (sent: number) => void): Promise<{ added: number; failed: File[]; error: unknown }> {
  let added = 0
  let error: unknown = null
  const failed: File[] = []
  for (const [i, picked] of files.entries()) {
    try {
      if (!picked.type.startsWith('image/')) throw new Error('Choose photos only.')
      const file = await billFile(picked, 'the work')
      added += (await api.post<{ added: number }>(`/progress/activities/${activityId}/photos`, { file })).data.added
    } catch (err) {
      failed.push(picked)
      error ??= err
    }
    onSent?.(i + 1)
  }
  return { added, failed, error }
}

/** WEB-107: takes a wrong photo off the work, everywhere it shows. */
export async function removeWorkPhoto(activityId: string, photoId: string, reason: string): Promise<void> {
  await api.delete(`/progress/activities/${activityId}/photos/${photoId}`, { params: { reason: reason.trim() || undefined } })
}

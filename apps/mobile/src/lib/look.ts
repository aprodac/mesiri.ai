import { Platform } from 'react-native'
import * as SecureStore from 'expo-secure-store'
import { reloadAppAsync } from 'expo'

// MOB-22: the look, read at once (not awaited) because every style is made as its file loads. The secure store is the
// phone's only storage that can be read that way; the look is no secret.

export type Look = 'day' | 'sun' | 'dusk'
export const LOOKS: Look[] = ['day', 'sun', 'dusk']
const KEY = 'mesiri_app_look'

function read(): Look {
  try {
    const kept = Platform.OS === 'web' ? globalThis.localStorage?.getItem(KEY) : SecureStore.getItem(KEY)
    return LOOKS.includes(kept as Look) ? (kept as Look) : 'day'
  } catch {
    return 'day'
  }
}

export const look: Look = read()

/** Keep the look and open the app again in it. What waits to be sent is on the phone, so nothing is lost. */
export async function setLook(next: Look): Promise<void> {
  if (next === look) return
  if (Platform.OS === 'web') {
    globalThis.localStorage?.setItem(KEY, next)
    globalThis.location?.reload()
    return
  }
  SecureStore.setItem(KEY, next)
  await reloadAppAsync()
}

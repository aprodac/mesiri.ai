import { Platform, Vibration } from 'react-native'

// MOB-22: a short buzz, felt through a glove and in noise: saved is one, something wrong is two. Android only: an
// iPhone's plain vibration is a half-second rumble, too much for this.

export function buzz(kind: 'saved' | 'wrong' | 'mic'): void {
  if (Platform.OS !== 'android') return
  Vibration.vibrate(kind === 'wrong' ? [0, 60, 80, 60] : kind === 'saved' ? 40 : 20)
}

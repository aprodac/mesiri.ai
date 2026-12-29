import { Alert, Platform } from 'react-native'

/** Yes or no before something that can't be tapped back. The web build has no native dialog. */
export function ask(title: string, body: string, yes: string, no: string, then: () => void): void {
  if (Platform.OS === 'web') {
    if (globalThis.confirm?.(`${title}\n\n${body}`)) then()
    return
  }
  Alert.alert(title, body, [
    { text: no, style: 'cancel' },
    { text: yes, onPress: then },
  ])
}

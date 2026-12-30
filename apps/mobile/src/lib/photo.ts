import * as FileSystem from 'expo-file-system/legacy'
import { Platform } from 'react-native'
import * as ImagePicker from 'expo-image-picker'
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator'

/** Long side, in pixels: small enough for a weak signal, a bill's small print still readable. */
const LONG_SIDE = 1600
/** The server takes a photo of 700 KB at most (domains/expenses/bill_file.py). */
const MOST_BYTES = 690 * 1024

async function sizeOf(uri: string): Promise<number> {
  try {
    if (Platform.OS === 'web') return (await (await fetch(uri)).blob()).size
    const info = await FileSystem.getInfoAsync(uri)
    return info.exists ? info.size : 0
  } catch {
    return 0 // not known: sent as it is, and the server says if it is too big
  }
}

/** MOB-17: a photo for Mesiri, from the camera or chosen on the phone, made small. Null when the person closed it;
 *  throws when the camera could not be opened. */
export async function takePhoto(from: 'camera' | 'library'): Promise<string | null> {
  if (from === 'camera' && !(await ImagePicker.requestCameraPermissionsAsync()).granted) throw new Error('camera')
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], quality: 0.8, exif: false }
  const got = from === 'camera' ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options)
  const photo = got.canceled ? undefined : got.assets[0]
  if (!photo) return null
  return small(photo)
}

/** Several photos chosen on the phone, each made small (MOB-49). Empty when the person closed it. */
export async function choosePhotos(most: number): Promise<string[]> {
  const got = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.8, exif: false, allowsMultipleSelection: true, selectionLimit: most })
  const out: string[] = []
  for (const photo of got.canceled ? [] : got.assets.slice(0, most)) out.push(await small(photo))
  return out
}

async function small(photo: { uri: string; width: number; height: number }): Promise<string> {
  const edit = ImageManipulator.manipulate(photo.uri)
  if (Math.max(photo.width, photo.height) > LONG_SIDE) edit.resize(photo.width >= photo.height ? { width: LONG_SIDE } : { height: LONG_SIDE })
  const image = await edit.renderAsync()
  // A busy picture (steel, gravel) can still be too big for the server, so it is squeezed until it fits.
  let uri = ''
  for (const compress of [0.7, 0.5, 0.3]) {
    uri = (await image.saveAsync({ format: SaveFormat.JPEG, compress })).uri
    if ((await sizeOf(uri)) <= MOST_BYTES) break
  }
  return uri
}

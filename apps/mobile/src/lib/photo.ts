import * as ImagePicker from 'expo-image-picker'
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator'
import { base64Of } from './api'

/** Long side, in pixels: small enough for a weak signal, a bill's small print still readable. */
const LONG_SIDE = 1600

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

/** The API takes a photo of 700 KB at most (base64 is a third longer). */
const MOST_BASE64 = 680 * 1024 * (4 / 3)

async function small(photo: { uri: string; width: number; height: number }): Promise<string> {
  let out = photo.uri
  // A busy picture (gravel, leaves) can stay over the limit at the first size: then smaller.
  for (const [side, compress] of [[LONG_SIDE, 0.7], [1280, 0.5], [960, 0.45]] as const) {
    const edit = ImageManipulator.manipulate(photo.uri)
    if (Math.max(photo.width, photo.height) > side) edit.resize(photo.width >= photo.height ? { width: side } : { height: side })
    out = (await (await edit.renderAsync()).saveAsync({ format: SaveFormat.JPEG, compress })).uri
    if ((await base64Of(out)).length <= MOST_BASE64) break
  }
  return out
}

/** Several photos chosen on the phone, each made small. Empty when the person closed it. */
export async function choosePhotos(most: number): Promise<string[]> {
  const got = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.8, exif: false, allowsMultipleSelection: true, selectionLimit: most })
  const out: string[] = []
  for (const photo of got.canceled ? [] : got.assets.slice(0, most)) out.push(await small(photo))
  return out
}

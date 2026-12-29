import * as ImagePicker from 'expo-image-picker'
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator'
import { base64Of } from './api'

/** MOB-26: the check-in photo, taken now with the camera (never chosen from the gallery) and made small enough for a
 *  weak signal. Null when the person closed the camera; throws when it could not be opened. */
export async function takeSelfie(): Promise<string | null> {
  if (!(await ImagePicker.requestCameraPermissionsAsync()).granted) throw new Error('camera')
  const shot = await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], cameraType: ImagePicker.CameraType.front, quality: 0.7, exif: false })
  const photo = shot.canceled ? undefined : shot.assets[0]
  if (!photo) return null
  const small = await (await ImageManipulator.manipulate(photo.uri).resize({ width: 720 }).renderAsync()).saveAsync({ format: SaveFormat.JPEG, compress: 0.6 })
  return small.uri
}

/** The API takes a photo of 700 KB at most (base64 is a third longer). */
const MAX_BASE64 = 680 * 1024 * (4 / 3)

async function smallEnough(uri: string, width: number, height: number): Promise<string> {
  const longest = Math.max(width, height)
  let out = uri
  for (const [side, compress] of [[1600, 0.65], [1280, 0.5], [960, 0.45]] as const) {
    const context = ImageManipulator.manipulate(uri)
    if (longest > side) context.resize(width >= height ? { width: side } : { height: side })
    out = (await (await context.renderAsync()).saveAsync({ format: SaveFormat.JPEG, compress })).uri
    if ((await base64Of(out)).length <= MAX_BASE64) break
  }
  return out
}

/** MOB-17: photos of the work, from the camera (one) or the gallery (up to `most`), each small enough to send from
 *  site. Empty when the person closed it; throws 'camera' when the camera is not allowed. */
export async function sitePhotos(from: 'camera' | 'gallery', most: number): Promise<string[]> {
  if (from === 'camera' && !(await ImagePicker.requestCameraPermissionsAsync()).granted) throw new Error('camera')
  const picked =
    from === 'camera'
      ? await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], quality: 0.8, exif: false })
      : await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.8, exif: false, allowsMultipleSelection: true, selectionLimit: most })
  if (picked.canceled) return []
  const out: string[] = []
  for (const photo of picked.assets.slice(0, most)) out.push(await smallEnough(photo.uri, photo.width, photo.height))
  return out
}

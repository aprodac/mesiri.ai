import * as ImagePicker from 'expo-image-picker'
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator'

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
  const edit = ImageManipulator.manipulate(photo.uri)
  if (Math.max(photo.width, photo.height) > LONG_SIDE) edit.resize(photo.width >= photo.height ? { width: LONG_SIDE } : { height: LONG_SIDE })
  return (await (await edit.renderAsync()).saveAsync({ format: SaveFormat.JPEG, compress: 0.7 })).uri
}

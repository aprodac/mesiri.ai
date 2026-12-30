import * as ImagePicker from 'expo-image-picker'
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator'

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

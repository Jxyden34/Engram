import { useEffect, useRef, useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import * as Picker from 'expo-image-picker';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import { colors } from './theme';

type Props = {
  project: string;
  disabled: boolean;
  sharedUri?: string;
  clearShare: () => void;
  upload: (body: FormData) => Promise<{ duplicate: boolean }>;
};

export default function PhotoCapture({ project, disabled, sharedUri, clearShare, upload }: Props) {
  const [uri, setUri] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const mounted = useRef(true);
  const working = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const selected = sharedUri || uri;

  async function act(task: () => Promise<void>) {
    if (working.current || disabled) return;
    working.current = true;
    setMessage(''); setBusy(true);
    try { await task(); }
    catch (e) { if (mounted.current) setMessage(e instanceof Error ? e.message : 'Could not open this photo.'); }
    finally { working.current = false; if (mounted.current) setBusy(false); }
  }

  async function pick(camera: boolean) {
    if (camera && !(await Picker.requestCameraPermissionsAsync()).granted) {
      setMessage('Allow camera access in Settings or choose a photo from your library.');
      return;
    }
    const open = camera ? Picker.launchCameraAsync : Picker.launchImageLibraryAsync;
    const result = await open({ mediaTypes: ['images'], quality: 1, exif: false });
    if (!result.canceled && mounted.current) setUri(result.assets[0].uri);
  }

  function discard() {
    setUri('');
    if (sharedUri) clearShare();
  }

  async function send() {
    const context = ImageManipulator.manipulate(selected);
    const original = await context.renderAsync();
    const { width, height } = original;
    const scale = Math.min(1, 3072 / Math.max(width, height));
    if (scale < 1) context.resize({ width: Math.max(1, Math.round(width * scale)) });
    const image = scale < 1 ? await context.renderAsync() : original;
    const jpeg = await image.saveAsync({ format: SaveFormat.JPEG, compress: 0.9 });
    if (!mounted.current) return;
    const form = new FormData();
    form.append('file', { uri: jpeg.uri, type: 'image/jpeg', name: 'photo.jpg' } as unknown as Blob);
    const result = await upload(form);
    if (!mounted.current) return;
    discard();
    setMessage(result.duplicate ? 'This photo is already in Documents.' : 'Photo uploaded for text recognition. Review suggestions in Memory Inbox.');
  }

  return <View style={styles.box}>
    {selected ? <>
      <Image source={{ uri: selected }} style={styles.preview} resizeMode="contain" accessibilityLabel="Selected photo for review" />
      <Text style={styles.hint}>Upload this photo to {project} for text recognition?</Text>
      <View style={styles.row}>
        <Pressable accessibilityRole="button" disabled={busy || disabled} style={styles.button} onPress={() => void act(send)}>
          <Text style={styles.link}>{busy ? 'Uploading…' : 'Upload photo'}</Text>
        </Pressable>
        <Pressable accessibilityRole="button" disabled={busy} style={styles.button} onPress={discard}><Text style={styles.hint}>Discard</Text></Pressable>
      </View>
    </> : <View style={styles.row}>
      <Pressable accessibilityRole="button" style={styles.button} disabled={busy || disabled} onPress={() => void act(() => pick(true))}><Text style={styles.link}>Take photo</Text></Pressable>
      <Pressable accessibilityRole="button" style={styles.button} disabled={busy || disabled} onPress={() => void act(() => pick(false))}><Text style={styles.link}>Choose photo</Text></Pressable>
    </View>}
    {!!message && <Text accessibilityLiveRegion="polite" style={styles.hint}>{message}</Text>}
  </View>;
}

const styles = StyleSheet.create({
  box: { gap: 8, marginVertical: 8 },
  row: { flexDirection: 'row', gap: 10, flexWrap: 'wrap' },
  button: { minHeight: 46, justifyContent: 'center', paddingHorizontal: 16, backgroundColor: colors.surface, borderRadius: 12 },
  preview: { width: '100%', height: 180, borderRadius: 12, backgroundColor: colors.input },
  link: { color: colors.accent, fontWeight: '600', fontSize: 15 },
  hint: { color: colors.body, fontSize: 15, lineHeight: 21 },
});

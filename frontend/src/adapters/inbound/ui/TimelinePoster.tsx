import { Image, StyleSheet } from 'react-native';

export interface TimelinePosterProps { readonly uri: string; onError(): void; posterRef?: (element: unknown) => void }

export function TimelinePoster({ uri, onError, posterRef }: TimelinePosterProps) {
  return <Image ref={posterRef} accessible={false} source={{ uri }} resizeMode="cover" style={StyleSheet.absoluteFill} onError={onError} />;
}

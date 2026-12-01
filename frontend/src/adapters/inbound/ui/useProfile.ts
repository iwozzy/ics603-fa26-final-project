import { useContext, useSyncExternalStore } from 'react';
import { initialProfileState } from '../../../application/profile-store';
import { ProfileContext } from './ProfileContext';
const serverSnapshot = () => initialProfileState;
export function useProfile() {
  const store = useContext(ProfileContext);
  if (!store) throw new Error('ProfileContext is required');
  const state = useSyncExternalStore(store.subscribe, store.getSnapshot, serverSnapshot);
  return { state, follow: store.requestFollow, unfollow: store.requestUnfollow, save: store.requestSave, remove: store.requestRemove, setSeen: store.requestSetSeen, refresh: store.refresh };
}

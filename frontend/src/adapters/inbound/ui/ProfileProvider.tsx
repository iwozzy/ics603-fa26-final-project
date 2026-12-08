import { useEffect, type PropsWithChildren } from 'react';
import type { ProfileStore } from '../../../application/profile-store';
import { ProfileContext } from './ProfileContext';
export function ProfileProvider({ store, children }: PropsWithChildren<{ store: ProfileStore }>) {
  useEffect(() => {
    store.start();
    return () => { store.stop(); };
  }, [store]);
  return <ProfileContext.Provider value={store}>{children}</ProfileContext.Provider>;
}

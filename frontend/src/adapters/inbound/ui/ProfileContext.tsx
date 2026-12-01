import { createContext } from 'react';
import type { ProfileStore } from '../../../application/profile-store';
export const ProfileContext = createContext<ProfileStore | null>(null);

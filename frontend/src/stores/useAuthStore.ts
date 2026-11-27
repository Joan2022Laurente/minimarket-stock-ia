import { create } from 'zustand';
import { UserProfile } from '../types/auth';

interface AuthState {
  user: UserProfile | null;
  token: string | null;
  isAuthenticated: boolean;
  serviceUnavailable: boolean;
  login: (token: string, user: UserProfile) => void;
  setUser: (user: UserProfile) => void;
  setServiceUnavailable: (unavailable: boolean) => void;
  logout: () => void;
}

function readStoredUser(): UserProfile | null {
  try {
    const raw = localStorage.getItem('buenvecino_user');
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.id === 'string' && (parsed.rol === 'administrador' || parsed.rol === 'cajero')) {
      return parsed as UserProfile;
    }
    localStorage.removeItem('buenvecino_user');
    return null;
  } catch {
    localStorage.removeItem('buenvecino_user');
    return null;
  }
}

export const useAuthStore = create<AuthState>((set) => {
  const savedToken = localStorage.getItem('buenvecino_token');
  const savedUser = savedToken ? readStoredUser() : null;

  return {
    token: savedToken,
    user: savedUser,
    isAuthenticated: Boolean(savedToken),
    serviceUnavailable: false,
    login: (token: string, user: UserProfile) => {
      localStorage.setItem('buenvecino_token', token);
      localStorage.setItem('buenvecino_user', JSON.stringify(user));
      set({ token, user, isAuthenticated: true, serviceUnavailable: false });
    },
    setUser: (user: UserProfile) => {
      localStorage.setItem('buenvecino_user', JSON.stringify(user));
      set({ user, serviceUnavailable: false });
    },
    setServiceUnavailable: (unavailable: boolean) => {
      set({ serviceUnavailable: unavailable });
    },
    logout: () => {
      localStorage.removeItem('buenvecino_token');
      localStorage.removeItem('buenvecino_user');
      set({ token: null, user: null, isAuthenticated: false, serviceUnavailable: false });
    },
  };
});

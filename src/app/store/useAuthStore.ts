import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface User {
  id: number;
  email: string;
  created_at: string;
  // Missing from logins saved in the browser before names and photos existed.
  first_name?: string | null;
  last_name?: string | null;
  photo?: string | null; // data URL
  is_admin?: boolean; // only decides what to show; the server checks it on every request
}

interface AuthStore {
  token: string | null;
  user: User | null;
  hydrated: boolean;
  login: (token: string, user: User) => void;
  register: (token: string, user: User) => void;
  updateUser: (user: User) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthStore>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      hydrated: false,
      login: (token, user) => set({ token, user }),
      register: (token, user) => set({ token, user }),
      updateUser: (user) => set({ user }),
      logout: () => set({ token: null, user: null }),
    }),
    {
      name: 'ahaia-auth',
      // `hydrated` itself is never persisted — it only means "localStorage has been read".
      partialize: (state) => ({ token: state.token, user: state.user }),
    },
  ),
);

// localStorage is synchronous, so rehydration can finish while create() above is
// still running — a callback referencing useAuthStore inside the persist options
// then hits it before it's assigned and `hydrated` never becomes true (a hard
// reload of /library sat on "Loading your materials..." forever). Setting it from
// out here works whether hydration already finished or happens later.
// Browser only: during server rendering there's no localStorage, zustand doesn't
// attach `.persist` at all, and `hydrated` must stay false anyway.
if (typeof window !== 'undefined' && useAuthStore.persist) {
  if (useAuthStore.persist.hasHydrated()) {
    useAuthStore.setState({ hydrated: true });
  } else {
    useAuthStore.persist.onFinishHydration(() => useAuthStore.setState({ hydrated: true }));
  }
}

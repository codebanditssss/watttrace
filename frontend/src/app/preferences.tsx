import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from 'react';

export type Appearance = {
  theme: 'slate' | 'emerald' | 'amber';
  mode: 'light' | 'dark';
  texture: 'plain' | 'grid' | 'dots' | 'hatch';
  fontSize: 'small' | 'default' | 'large';
};
export type LocalProfile = { name: string; email: string; plant: string; role: string };
const DEFAULTS: Appearance = { theme: 'slate', mode: 'light', texture: 'plain', fontSize: 'default' };
const APPEARANCE_KEY = 'tonnetrace.appearance';
const PROFILE_KEY = 'tonnetrace.local-profile';

function read(key: string): unknown {
  try { return JSON.parse(localStorage.getItem(key) ?? 'null'); } catch { return null; }
}
function storedAppearance(): Appearance {
  const saved = read(APPEARANCE_KEY) as Partial<Appearance> | null;
  return {
    theme: ['slate', 'emerald', 'amber'].includes(saved?.theme ?? '') ? saved!.theme! : DEFAULTS.theme,
    mode: saved?.mode === 'dark' ? 'dark' : 'light',
    texture: ['plain', 'grid', 'dots', 'hatch'].includes(saved?.texture ?? '') ? saved!.texture! : DEFAULTS.texture,
    fontSize: ['small', 'default', 'large'].includes(saved?.fontSize ?? '') ? saved!.fontSize! : DEFAULTS.fontSize,
  };
}
function storedProfile(): LocalProfile | null {
  const value = read(PROFILE_KEY) as Partial<LocalProfile> | null;
  if (!value || typeof value.name !== 'string' || typeof value.email !== 'string') return null;
  return { name: value.name, email: value.email, plant: typeof value.plant === 'string' ? value.plant : '', role: typeof value.role === 'string' ? value.role : '' };
}
type PreferencesContextValue = {
  appearance: Appearance;
  lakeImage: string;
  setAppearance: (value: Appearance) => void;
  profile: LocalProfile | null;
  saveProfile: (value: LocalProfile | null) => void;
  storageError: string | null;
  appearanceOpen: boolean;
  setAppearanceOpen: (open: boolean) => void;
};
const PreferencesContext = createContext<PreferencesContextValue | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [appearance, updateAppearance] = useState(storedAppearance);
  const lakeImage = appearance.mode === 'dark' ? '/night-lake.webp' : '/lake.webp';
  const [profile, updateProfile] = useState(storedProfile);
  const [storageError, setStorageError] = useState<string | null>(null);
  const [appearanceOpen, setAppearanceOpen] = useState(false);
  const persist = (key: string, value: unknown) => {
    try {
      if (value === null) localStorage.removeItem(key);
      else localStorage.setItem(key, JSON.stringify(value));
      setStorageError(null);
    } catch { setStorageError('Device storage is unavailable. Changes last only for this visit.'); }
  };
  const setAppearance = (value: Appearance) => { updateAppearance(value); persist(APPEARANCE_KEY, value); };
  const saveProfile = (value: LocalProfile | null) => { updateProfile(value); persist(PROFILE_KEY, value); };
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.theme = appearance.theme;
    root.dataset.mode = appearance.mode;
    root.style.setProperty('--lake-image', `url("${lakeImage}")`);
    root.dataset.texture = appearance.texture;
    root.dataset.fontSize = appearance.fontSize;
    root.style.colorScheme = appearance.mode;
    window.dispatchEvent(new Event('tonnetrace:appearance'));
  }, [appearance, lakeImage]);
  return <PreferencesContext.Provider value={{ appearance, lakeImage, setAppearance, profile, saveProfile, storageError, appearanceOpen, setAppearanceOpen }}>{children}</PreferencesContext.Provider>;
}

export function usePreferences() {
  const value = useContext(PreferencesContext);
  if (!value) throw new Error('PreferencesProvider is required');
  return value;
}

export type ThemePref = 'auto' | 'light' | 'dark';

const KEY = 'cl_theme';

export function getThemePref(): ThemePref {
  const v = localStorage.getItem(KEY);
  return v === 'light' || v === 'dark' ? v : 'auto';
}

function systemPrefersDark(): boolean {
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

/** Setzt data-theme am <html> und die Browser-Leistenfarbe. */
export function applyTheme(pref: ThemePref): 'light' | 'dark' {
  const resolved = pref === 'auto' ? (systemPrefersDark() ? 'dark' : 'light') : pref;
  document.documentElement.setAttribute('data-theme', resolved);
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', resolved === 'dark' ? '#17111c' : '#fbf7f8');
  return resolved;
}

export function setThemePref(pref: ThemePref): void {
  if (pref === 'auto') localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, pref);
  applyTheme(pref);
}

/** Bei "auto" dem Wechsel der Systemeinstellung folgen. Gibt eine Aufraeum-Funktion zurueck. */
export function watchSystemTheme(): () => void {
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const onChange = () => { if (getThemePref() === 'auto') applyTheme('auto'); };
  mq.addEventListener('change', onChange);
  return () => mq.removeEventListener('change', onChange);
}

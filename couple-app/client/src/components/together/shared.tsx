import type { ReactNode } from 'react';
import type { ProfileData, UserRole } from '../../types';
import type { Partner } from '../../featuresApi';

export interface PanelProps {
  profile: ProfileData;
  role: UserRole;
  showToast: (msg: string) => void;
}

export function partnerName(profile: ProfileData, p: Partner | 'Beide' | string | null | undefined): string {
  if (p === 'Partner A') return profile.partner_a_name || 'Partner A';
  if (p === 'Partner B') return profile.partner_b_name || 'Partner B';
  if (p === 'Beide') return 'Beide';
  return p || '';
}

export const me = (role: UserRole): Partner => (role === 'Partner B' ? 'Partner B' : 'Partner A');
export const other = (p: Partner): Partner => (p === 'Partner A' ? 'Partner B' : 'Partner A');

/** Textfarbe je Partner (A = Beere, B = Lagune). */
export const partnerText = (p: string | null | undefined) =>
  p === 'Partner A' ? 'text-pink-600' : p === 'Partner B' ? 'text-purple-600' : 'text-gray-600';

export const inputCls =
  'w-full bg-white border border-gray-200 rounded-xl px-3 py-2 text-xs focus:outline-none focus:border-pink-400 shadow-xs min-w-0 text-gray-800';

export const primaryBtn =
  'bg-[var(--color-primary)] hover:bg-[var(--color-primary-dark)] text-white rounded-xl text-xs font-black shadow-xs transition-all active:scale-95 disabled:opacity-50 disabled:active:scale-100';

/** Kleine Auswahlknoepfe (Segmente). */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { value: T; label: ReactNode }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="flex bg-gray-100 p-0.5 rounded-xl gap-0.5 w-full">
      {options.map(o => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          aria-pressed={value === o.value}
          className={`flex-1 min-w-0 truncate px-2 py-1.5 rounded-[10px] text-[11px] font-extrabold transition-all ${
            value === o.value ? 'bg-white text-gray-900 shadow-xs' : 'text-gray-500 hover:text-gray-800'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function EmptyState({ icon, text }: { icon: ReactNode; text: string }) {
  return (
    <div className="glass-panel p-6 text-center text-gray-400 rounded-2xl">
      <div className="mx-auto mb-1.5 opacity-40 flex justify-center">{icon}</div>
      <p className="text-xs font-semibold">{text}</p>
    </div>
  );
}

export function LoadingState() {
  return (
    <div className="space-y-2" aria-busy="true" aria-label="Wird geladen">
      {[0, 1, 2].map(i => (
        <div key={i} className="glass-panel h-12 rounded-xl animate-pulse" />
      ))}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="glass-panel p-4 rounded-2xl text-center space-y-2">
      <p className="text-xs font-bold text-rose-600">{message}</p>
      <button type="button" onClick={onRetry} className={`${primaryBtn} px-3 py-1.5`}>
        Erneut versuchen
      </button>
    </div>
  );
}

export const errMsg = (e: unknown): string => (e instanceof Error ? e.message : 'Unbekannter Fehler');

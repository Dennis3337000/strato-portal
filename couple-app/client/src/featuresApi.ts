// API der erweiterten Funktionen (backend/features.py). Diese Daten leben nur auf dem Server,
// deshalb gibt es hier keinen Offline-Fallback: Fehler werden als Error mit lesbarer Meldung geworfen.

export type Partner = 'Partner A' | 'Partner B';
export type Assignee = Partner | 'Beide';
export type Repeat = 'none' | 'daily' | 'weekly' | 'monthly';
export type WatchKind = 'Film' | 'Serie' | 'Restaurant' | 'Reise' | 'Spiel' | 'Buch' | 'Sonstiges';

export interface Expense {
  id: number;
  title: string;
  amount_cents: number;
  paid_by: Partner;
  share_a_pct: number;
  category: string;
  date: string;
  kind: 'expense' | 'settlement';
  created_at: string;
}

export interface Balance {
  owed_by: Partner | null;
  owed_to: Partner | null;
  amount_cents: number;
}

export interface ExpenseSummary {
  month: string;
  balance: Balance;
  month_total_cents: number;
  by_category: { category: string; cents: number }[];
  paid: Record<Partner, number>;
}

export interface Task {
  id: number;
  title: string;
  assignee: Assignee;
  due_date: string | null;
  repeat: Repeat;
  is_done: boolean;
  done_at: string | null;
  done_by: Partner | null;
  created_by: string;
  created_at: string;
}

export interface Memory {
  id: number;
  title: string;
  date: string;
  description: string;
  emoji: string;
  author: string;
  created_at: string;
}

export interface GratitudeEntry {
  id: number;
  partner: Partner;
  text: string;
  date: string;
  created_at: string;
}

export interface WatchItem {
  id: number;
  title: string;
  kind: WatchKind;
  added_by: string;
  status: 'todo' | 'done';
  rating_a: number | null;
  rating_b: number | null;
  notes: string;
  created_at: string;
}

export interface OnThisDayItem {
  kind: 'memory' | 'event' | 'photo';
  title: string;
  date: string;
  emoji: string;
  years_ago: number;
}

export interface HomeSummary {
  today: string;
  tasks: { open_by_assignee: Record<Assignee, number>; overdue: number; next: Task[] };
  balance: Balance;
  gratitude_today: Record<Partner, boolean>;
  gratitude_streak: number;
  on_this_day: OnThisDayItem[];
}

export interface YearStats {
  year: number;
  dates_planned: number;
  photos: number;
  memories: number;
  gratitude_entries: number;
  gratitude_by: Partial<Record<Partner, number>>;
  tasks_done: number;
  tasks_done_by: Record<string, number>;
  spent_cents: number;
  coupons_redeemed: number;
  letters_opened: number;
  quiz_questions_answered: number;
  watched_together: number;
  bucket_done: number;
  hugs: number;
}

const BASE_URL = 'api';

function errorText(detail: unknown, status: number): string {
  if (typeof detail === 'string') return detail;
  // FastAPI-Validierungsfehler: Liste mit {msg: ...}
  if (Array.isArray(detail) && detail.length > 0 && typeof detail[0]?.msg === 'string') {
    return detail[0].msg.replace(/^Value error, /, '');
  }
  return `Serverfehler (${status})`;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}/${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    });
  } catch {
    throw new Error('Keine Verbindung zum Server');
  }
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    // Antwort ist kein JSON (z.B. Login-Seite nach abgelaufener Portal-Sitzung)
    throw new Error(res.ok ? 'Sitzung abgelaufen? Bitte Seite neu laden.' : `Serverfehler (${res.status})`);
  }
  if (!res.ok) {
    throw new Error(errorText((data as { detail?: unknown })?.detail, res.status));
  }
  return data as T;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const featuresApi = {
  // Haushaltskasse
  listExpenses: () => req<Expense[]>('expenses'),
  addExpense: (e: { title: string; amount_cents: number; paid_by: Partner; share_a_pct: number; category: string; date?: string }) =>
    req<Expense>('expenses', json('POST', e)),
  deleteExpense: (id: number) => req<{ success: boolean }>(`expenses/${id}`, json('DELETE')),
  expenseSummary: (month: string) => req<ExpenseSummary>(`expenses/summary?month=${encodeURIComponent(month)}`),
  settleExpenses: () => req<{ settlement: Expense; balance: Balance }>('expenses/settle', json('POST')),

  // Aufgaben
  listTasks: () => req<Task[]>('tasks'),
  addTask: (t: { title: string; assignee: Assignee; due_date?: string | null; repeat: Repeat; created_by?: string }) =>
    req<Task>('tasks', json('POST', t)),
  setTaskDone: (id: number, is_done: boolean, by: Partner | null) =>
    req<{ task: Task; next_task: Task | null }>(`tasks/${id}/done`, json('PUT', { is_done, by })),
  deleteTask: (id: number) => req<{ success: boolean }>(`tasks/${id}`, json('DELETE')),

  // Unsere Geschichte
  listMemories: () => req<Memory[]>('memories'),
  addMemory: (m: { title: string; date: string; description: string; emoji: string; author: string }) =>
    req<Memory>('memories', json('POST', m)),
  deleteMemory: (id: number) => req<{ success: boolean }>(`memories/${id}`, json('DELETE')),

  // Dankbarkeit
  listGratitude: () => req<GratitudeEntry[]>('gratitude?limit=200'),
  addGratitude: (partner: Partner, text: string) => req<GratitudeEntry>('gratitude', json('POST', { partner, text })),
  deleteGratitude: (id: number) => req<{ success: boolean }>(`gratitude/${id}`, json('DELETE')),

  // Merkliste
  listWatch: () => req<WatchItem[]>('watchlist'),
  addWatch: (title: string, kind: WatchKind, added_by: string) => req<WatchItem>('watchlist', json('POST', { title, kind, added_by })),
  updateWatch: (id: number, body: { status?: 'todo' | 'done'; rating_partner?: Partner; rating?: number; notes?: string }) =>
    req<WatchItem>(`watchlist/${id}`, json('PUT', body)),
  deleteWatch: (id: number) => req<{ success: boolean }>(`watchlist/${id}`, json('DELETE')),

  // Startseite, Rueckblick
  summary: () => req<HomeSummary>('summary'),
  stats: (year: number) => req<YearStats>(`stats?year=${year}`),
  exportUrl: `${BASE_URL}/export`,
};

// ---------------------------------------------------------------------------
// Hilfsfunktionen
// ---------------------------------------------------------------------------
const euro = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR' });

export const formatCents = (cents: number): string => euro.format(cents / 100);

/** "12,50" / "12.5" / "1.234,56" -> Cent. Ungueltig oder <= 0 -> null. */
export function parseEuroToCents(input: string): number | null {
  let s = input.trim().replace(/\s|€/g, '');
  if (!s) return null;
  if (s.includes(',')) s = s.replace(/\./g, '').replace(',', '.'); // deutsches Format mit Tausenderpunkten
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return null;
  const cents = Math.round(parseFloat(s) * 100);
  return cents > 0 ? cents : null;
}

/** Lokales Datum als YYYY-MM-DD (nicht toISOString, das waere UTC). */
export function isoDate(d: Date = new Date()): string {
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${m}-${day}`;
}

export function formatDateDe(iso: string | null | undefined, withYear = true): string {
  if (!iso || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return '';
  const [y, m, d] = iso.slice(0, 10).split('-');
  return withYear ? `${d}.${m}.${y}` : `${d}.${m}.`;
}

/** Ganze Tage von heute bis zum Datum (negativ = vergangen). */
export function daysFromToday(iso: string): number {
  const [y, m, d] = iso.split('-').map(Number);
  const target = new Date(y, m - 1, d);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((target.getTime() - today.getTime()) / 86_400_000);
}

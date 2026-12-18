import { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Plus, Scale, Wallet, X } from 'lucide-react';
import { featuresApi, formatCents, formatDateDe, isoDate, parseEuroToCents } from '../../featuresApi';
import type { Expense, ExpenseSummary, Partner } from '../../featuresApi';
import { EmptyState, ErrorState, LoadingState, Segmented, errMsg, inputCls, me, partnerName, partnerText, primaryBtn } from './shared';
import type { PanelProps } from './shared';

const CATEGORIES: { name: string; emoji: string }[] = [
  { name: 'Lebensmittel', emoji: '🛒' },
  { name: 'Restaurant', emoji: '🍝' },
  { name: 'Haushalt', emoji: '🧺' },
  { name: 'Freizeit', emoji: '🎳' },
  { name: 'Reisen', emoji: '✈️' },
  { name: 'Geschenke', emoji: '🎁' },
  { name: 'Wohnen', emoji: '🏠' },
  { name: 'Sonstiges', emoji: '✨' },
];
const catEmoji = (c: string) => CATEGORIES.find(x => x.name === c)?.emoji ?? (c === 'Ausgleich' ? '🤝' : '✨');

type Split = 'half' | 'a' | 'b';
const SPLIT_PCT: Record<Split, number> = { half: 50, a: 100, b: 0 };

function shiftMonth(month: string, delta: number): string {
  const [y, m] = month.split('-').map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

function monthLabel(month: string): string {
  const [y, m] = month.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString('de-DE', { month: 'long', year: 'numeric' });
}

export default function ExpensesPanel({ profile, role, showToast }: PanelProps) {
  const currentMonth = isoDate().slice(0, 7);
  const [month, setMonth] = useState(currentMonth);
  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [summary, setSummary] = useState<ExpenseSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState('');
  const [amount, setAmount] = useState('');
  const [paidBy, setPaidBy] = useState<Partner>(me(role));
  const [split, setSplit] = useState<Split>('half');
  const [category, setCategory] = useState('Lebensmittel');
  const [date, setDate] = useState(isoDate());

  const load = useCallback(async (m: string) => {
    setError(null);
    try {
      const [list, sum] = await Promise.all([featuresApi.listExpenses(), featuresApi.expenseSummary(m)]);
      setExpenses(list);
      setSummary(sum);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(month);
  }, [load, month]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const cents = parseEuroToCents(amount);
    if (!title.trim()) return showToast('Bitte einen Titel eingeben');
    if (cents === null) return showToast('Betrag bitte wie 12,50 eingeben');
    setBusy(true);
    try {
      await featuresApi.addExpense({ title: title.trim(), amount_cents: cents, paid_by: paidBy, share_a_pct: SPLIT_PCT[split], category, date });
      setTitle('');
      setAmount('');
      setSplit('half');
      setDate(isoDate());
      setShowForm(false);
      showToast(`${formatCents(cents)} eingetragen 💸`);
      await load(month);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (x: Expense) => {
    if (!window.confirm(`"${x.title}" (${formatCents(x.amount_cents)}) wirklich löschen?`)) return;
    try {
      await featuresApi.deleteExpense(x.id);
      showToast('Eintrag gelöscht');
      await load(month);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const handleSettle = async () => {
    const b = summary?.balance;
    if (!b || !b.owed_by || !b.owed_to) return;
    const text = `${partnerName(profile, b.owed_by)} zahlt ${partnerName(profile, b.owed_to)} ${formatCents(b.amount_cents)}. Als ausgeglichen eintragen?`;
    if (!window.confirm(text)) return;
    setBusy(true);
    try {
      await featuresApi.settleExpenses();
      showToast('Ausgeglichen! Ihr seid quitt 🤝');
      await load(month);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={() => { setLoading(true); load(month); }} />;

  const balance = summary?.balance;
  const monthItems = expenses.filter(x => x.date.slice(0, 7) === month);
  const maxCat = Math.max(1, ...(summary?.by_category.map(c => c.cents) ?? [1]));
  const paidA = summary?.paid['Partner A'] ?? 0;
  const paidB = summary?.paid['Partner B'] ?? 0;
  const paidTotal = paidA + paidB;

  return (
    <div className="space-y-3 animate-in">
      {/* Saldo */}
      <div className="glass-panel rounded-2xl p-4 text-center">
        <div className="text-[10px] uppercase tracking-widest font-extrabold text-gray-400 flex items-center justify-center gap-1">
          <Scale size={12} /> Kassenstand
        </div>
        {balance && balance.amount_cents > 0 && balance.owed_by && balance.owed_to ? (
          <>
            <p className="text-sm font-bold text-gray-600 mt-1">
              <span className={partnerText(balance.owed_by)}>{partnerName(profile, balance.owed_by)}</span> schuldet{' '}
              <span className={partnerText(balance.owed_to)}>{partnerName(profile, balance.owed_to)}</span>
            </p>
            <div className="text-3xl font-black gradient-text tabular my-1 font-display">{formatCents(balance.amount_cents)}</div>
            <button type="button" disabled={busy} onClick={handleSettle} className={`${primaryBtn} px-4 py-1.5 mt-1`}>
              🤝 Ausgleichen
            </button>
          </>
        ) : (
          <>
            <div className="text-2xl font-black text-emerald-600 my-1 font-display">Ihr seid quitt ✨</div>
            <p className="text-[11px] text-gray-400 font-semibold">Niemand schuldet dem anderen etwas.</p>
          </>
        )}
      </div>

      {/* Monatsuebersicht */}
      <div className="glass-panel rounded-2xl p-3.5 space-y-2.5">
        <div className="flex items-center justify-between">
          <button type="button" aria-label="Vorheriger Monat" onClick={() => setMonth(m => shiftMonth(m, -1))} className="p-1.5 rounded-full text-gray-400 hover:text-gray-700 hover:bg-gray-100">
            <ChevronLeft size={16} />
          </button>
          <div className="text-center">
            <div className="text-xs font-black text-gray-800 capitalize">{monthLabel(month)}</div>
            <div className="text-lg font-black text-gray-900 tabular font-display">{formatCents(summary?.month_total_cents ?? 0)}</div>
          </div>
          <button
            type="button"
            aria-label="Nächster Monat"
            disabled={month >= currentMonth}
            onClick={() => setMonth(m => shiftMonth(m, 1))}
            className="p-1.5 rounded-full text-gray-400 hover:text-gray-700 hover:bg-gray-100 disabled:opacity-30"
          >
            <ChevronRight size={16} />
          </button>
        </div>

        {paidTotal > 0 && (
          <div>
            <div className="flex h-2 rounded-full overflow-hidden bg-gray-100">
              <div className="bg-pink-500" style={{ width: `${(paidA / paidTotal) * 100}%` }} />
              <div className="bg-purple-500" style={{ width: `${(paidB / paidTotal) * 100}%` }} />
            </div>
            <div className="flex justify-between text-[10px] font-bold mt-1">
              <span className="text-pink-600">{partnerName(profile, 'Partner A')}: {formatCents(paidA)}</span>
              <span className="text-purple-600">{partnerName(profile, 'Partner B')}: {formatCents(paidB)}</span>
            </div>
          </div>
        )}

        {summary && summary.by_category.length > 0 ? (
          <div className="space-y-1.5 pt-1">
            {summary.by_category.map(c => (
              <div key={c.category} className="flex items-center gap-2 text-[11px]">
                <span className="w-24 shrink-0 truncate font-bold text-gray-600">{catEmoji(c.category)} {c.category}</span>
                <div className="flex-1 h-1.5 rounded-full bg-gray-100 overflow-hidden">
                  <div className="h-full gradient-bg rounded-full" style={{ width: `${(c.cents / maxCat) * 100}%` }} />
                </div>
                <span className="w-16 shrink-0 text-right font-extrabold text-gray-700 tabular">{formatCents(c.cents)}</span>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-[11px] text-center text-gray-400 font-semibold">Keine Ausgaben in diesem Monat.</p>
        )}
      </div>

      {/* Neue Ausgabe */}
      {!showForm ? (
        <button type="button" onClick={() => setShowForm(true)} className={`${primaryBtn} w-full py-2.5 flex items-center justify-center gap-1.5`}>
          <Plus size={15} /> Ausgabe eintragen
        </button>
      ) : (
        <form onSubmit={handleAdd} className="glass-panel rounded-2xl p-3.5 space-y-2.5 animate-pop">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-black text-gray-800">Neue Ausgabe</h4>
            <button type="button" aria-label="Schließen" onClick={() => setShowForm(false)} className="p-1 text-gray-400 hover:text-gray-700">
              <X size={15} />
            </button>
          </div>
          <div className="flex gap-2">
            <input className={`${inputCls} flex-[2]`} placeholder="Wofür? (z.B. Wocheneinkauf)" maxLength={80} value={title} onChange={e => setTitle(e.target.value)} required />
            <input className={`${inputCls} flex-1 text-right tabular`} placeholder="0,00 €" inputMode="decimal" value={amount} onChange={e => setAmount(e.target.value)} required />
          </div>
          <div>
            <label className="text-[10px] font-bold text-gray-400 uppercase block mb-1">Bezahlt von</label>
            <Segmented<Partner>
              value={paidBy}
              onChange={setPaidBy}
              options={[
                { value: 'Partner A', label: partnerName(profile, 'Partner A') },
                { value: 'Partner B', label: partnerName(profile, 'Partner B') },
              ]}
            />
          </div>
          <div>
            <label className="text-[10px] font-bold text-gray-400 uppercase block mb-1">Für wen</label>
            <Segmented<Split>
              value={split}
              onChange={setSplit}
              options={[
                { value: 'half', label: 'Halbe-halbe' },
                { value: 'a', label: `Nur ${partnerName(profile, 'Partner A')}` },
                { value: 'b', label: `Nur ${partnerName(profile, 'Partner B')}` },
              ]}
            />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {CATEGORIES.map(c => (
              <button
                key={c.name}
                type="button"
                onClick={() => setCategory(c.name)}
                aria-pressed={category === c.name}
                className={`px-2 py-1 rounded-full text-[10px] font-bold border transition-all ${
                  category === c.name ? 'bg-pink-50 border-pink-400 text-pink-700' : 'border-gray-200 text-gray-500 hover:border-gray-300'
                }`}
              >
                {c.emoji} {c.name}
              </button>
            ))}
          </div>
          <div className="flex gap-2">
            <input type="date" className={`${inputCls} flex-1`} value={date} max={isoDate()} onChange={e => setDate(e.target.value)} required />
            <button type="submit" disabled={busy} className={`${primaryBtn} px-4`}>
              Speichern
            </button>
          </div>
        </form>
      )}

      {/* Liste */}
      {monthItems.length === 0 ? (
        <EmptyState icon={<Wallet size={28} />} text="Noch keine Einträge in diesem Monat." />
      ) : (
        <div className="space-y-1.5">
          {monthItems.map(x => {
            const settlement = x.kind === 'settlement';
            const forWhom = x.share_a_pct === 50 ? 'geteilt' : x.share_a_pct === 100 ? `für ${partnerName(profile, 'Partner A')}` : `für ${partnerName(profile, 'Partner B')}`;
            return (
              <div key={x.id} className={`glass-panel rounded-xl p-2.5 flex items-center gap-2.5 ${settlement ? 'opacity-75' : ''}`}>
                <div className="w-8 h-8 rounded-full bg-gray-100 flex items-center justify-center text-base shrink-0">{catEmoji(x.category)}</div>
                <div className="flex-1 min-w-0">
                  <div className="text-xs font-extrabold text-gray-800 truncate">{settlement ? 'Ausgleichszahlung' : x.title}</div>
                  <div className="text-[10px] text-gray-400 font-semibold truncate">
                    {formatDateDe(x.date, false)} · <span className={partnerText(x.paid_by)}>{partnerName(profile, x.paid_by)}</span>
                    {settlement ? ' hat bezahlt' : ` hat bezahlt · ${forWhom}`}
                  </div>
                </div>
                <div className="text-xs font-black text-gray-800 tabular shrink-0">{formatCents(x.amount_cents)}</div>
                <button type="button" aria-label="Löschen" onClick={() => handleDelete(x)} className="text-gray-300 hover:text-rose-500 p-1 shrink-0">
                  <X size={13} />
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

import { useCallback, useEffect, useMemo, useState } from 'react';
import { BookHeart, Plus, X } from 'lucide-react';
import { daysFromToday, featuresApi, formatDateDe, isoDate } from '../../featuresApi';
import type { Memory } from '../../featuresApi';
import { EmptyState, ErrorState, LoadingState, errMsg, inputCls, me, partnerName, primaryBtn } from './shared';
import type { PanelProps } from './shared';

const EMOJIS = ['💗', '💍', '✈️', '🏠', '🎉', '🌅', '🐾', '🎂', '🍷', '⭐'];

function agoLabel(iso: string): string {
  const days = -daysFromToday(iso);
  if (days < 0) return `in ${-days} Tagen`;
  if (days === 0) return 'heute';
  if (days < 31) return `vor ${days} ${days === 1 ? 'Tag' : 'Tagen'}`;
  const months = Math.floor(days / 30.44);
  if (months < 12) return `vor ${months} ${months === 1 ? 'Monat' : 'Monaten'}`;
  const years = Math.floor(days / 365.25);
  return `vor ${years} ${years === 1 ? 'Jahr' : 'Jahren'}`;
}

export default function MemoriesPanel({ profile, role, showToast }: PanelProps) {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [title, setTitle] = useState('');
  const [date, setDate] = useState(isoDate());
  const [emoji, setEmoji] = useState('💗');
  const [description, setDescription] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setMemories(await featuresApi.listMemories());
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !date) return;
    setBusy(true);
    try {
      const created = await featuresApi.addMemory({ title: title.trim(), date, description: description.trim(), emoji, author: me(role) });
      setMemories(prev => [created, ...prev].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id));
      setTitle('');
      setDescription('');
      setEmoji('💗');
      setDate(isoDate());
      setShowForm(false);
      showToast('Erinnerung festgehalten 📖');
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (m: Memory) => {
    if (!window.confirm(`Erinnerung "${m.title}" löschen?`)) return;
    try {
      await featuresApi.deleteMemory(m.id);
      setMemories(prev => prev.filter(x => x.id !== m.id));
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  // Nach Jahr gruppiert, neueste zuerst; der Kennenlerntag aus dem Profil steht unten als Anfangspunkt
  const byYear = useMemo(() => {
    const map = new Map<string, Memory[]>();
    for (const m of memories) {
      const y = m.date.slice(0, 4);
      map.set(y, [...(map.get(y) ?? []), m]);
    }
    return [...map.entries()].sort((a, b) => b[0].localeCompare(a[0]));
  }, [memories]);

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={() => { setLoading(true); load(); }} />;

  return (
    <div className="space-y-3 animate-in">
      {!showForm ? (
        <button type="button" onClick={() => setShowForm(true)} className={`${primaryBtn} w-full py-2.5 flex items-center justify-center gap-1.5`}>
          <Plus size={15} /> Erinnerung hinzufügen
        </button>
      ) : (
        <form onSubmit={handleAdd} className="glass-panel rounded-2xl p-3.5 space-y-2.5 animate-pop">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-black text-gray-800">Neuer Meilenstein</h4>
            <button type="button" aria-label="Schließen" onClick={() => setShowForm(false)} className="p-1 text-gray-400 hover:text-gray-700">
              <X size={15} />
            </button>
          </div>
          <div className="flex gap-2">
            <input className={`${inputCls} flex-[2]`} placeholder="Was ist passiert? (z.B. Erster Urlaub)" maxLength={100} value={title} onChange={e => setTitle(e.target.value)} required />
            <input type="date" aria-label="Datum" className={`${inputCls} flex-1`} value={date} onChange={e => setDate(e.target.value)} required />
          </div>
          <div className="flex gap-1 flex-wrap">
            {EMOJIS.map(em => (
              <button
                key={em}
                type="button"
                aria-pressed={emoji === em}
                onClick={() => setEmoji(em)}
                className={`w-8 h-8 rounded-full text-base transition-all ${emoji === em ? 'bg-pink-100 ring-2 ring-pink-400 scale-110' : 'bg-gray-100'}`}
              >
                {em}
              </button>
            ))}
          </div>
          <textarea
            rows={3}
            maxLength={1000}
            placeholder="Erzähl die Geschichte dazu (optional) ..."
            className={`${inputCls} resize-none letter-text text-sm`}
            value={description}
            onChange={e => setDescription(e.target.value)}
          />
          <button type="submit" disabled={busy} className={`${primaryBtn} w-full py-2`}>
            Festhalten
          </button>
        </form>
      )}

      {memories.length === 0 && !profile.start_date ? (
        <EmptyState icon={<BookHeart size={28} />} text="Eure Geschichte beginnt hier. Haltet die großen und kleinen Momente fest." />
      ) : (
        <div className="relative pl-6">
          {/* der Faden */}
          <div className="absolute left-[11px] top-2 bottom-2 w-[3px] rounded-full gradient-bg opacity-60" aria-hidden="true" />
          {byYear.map(([year, list]) => (
            <div key={year} className="mb-3">
              <div className="relative -ml-6 mb-1.5 flex items-center gap-2">
                <span className="w-[25px] h-[25px] rounded-full gradient-bg text-white text-[9px] font-black flex items-center justify-center shadow-xs">
                  {year.slice(2)}
                </span>
                <span className="text-sm font-black text-gray-800 font-display">{year}</span>
              </div>
              <div className="space-y-2">
                {list.map(m => (
                  <div key={m.id} className="relative glass-panel rounded-2xl p-3">
                    <span className="absolute -left-[21px] top-3.5 w-[11px] h-[11px] rounded-full bg-white border-2 border-pink-400" aria-hidden="true" />
                    <div className="flex items-start gap-2.5">
                      <span className="text-2xl shrink-0 leading-none mt-0.5">{m.emoji || '💗'}</span>
                      <div className="flex-1 min-w-0">
                        <div className="text-xs font-black text-gray-800 break-words">{m.title}</div>
                        <div className="text-[10px] text-gray-400 font-bold">
                          {formatDateDe(m.date)} · {agoLabel(m.date)}
                          {m.author ? ` · ${partnerName(profile, m.author)}` : ''}
                        </div>
                        {m.description && <p className="letter-text text-[13px] text-gray-600 mt-1 whitespace-pre-line break-words">{m.description}</p>}
                      </div>
                      <button type="button" aria-label="Löschen" onClick={() => remove(m)} className="text-gray-300 hover:text-rose-500 p-0.5 shrink-0">
                        <X size={12} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
          {profile.start_date && (
            <div className="relative glass-panel rounded-2xl p-3 text-center">
              <span className="absolute -left-[21px] top-3.5 w-[11px] h-[11px] rounded-full gradient-bg" aria-hidden="true" />
              <div className="text-xl">💞</div>
              <div className="text-xs font-black text-gray-800">Hier hat alles angefangen</div>
              <div className="text-[10px] text-gray-400 font-bold">
                {formatDateDe(profile.start_date)} · {agoLabel(profile.start_date)}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

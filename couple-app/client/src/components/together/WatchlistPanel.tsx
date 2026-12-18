import { useCallback, useEffect, useState } from 'react';
import { Check, Clapperboard, Plus, Shuffle, Star, Undo2, X } from 'lucide-react';
import { featuresApi } from '../../featuresApi';
import type { Partner, WatchItem, WatchKind } from '../../featuresApi';
import { EmptyState, ErrorState, LoadingState, errMsg, inputCls, me, partnerName, primaryBtn } from './shared';
import type { PanelProps } from './shared';

const KINDS: { kind: WatchKind; emoji: string }[] = [
  { kind: 'Film', emoji: '🎬' },
  { kind: 'Serie', emoji: '📺' },
  { kind: 'Restaurant', emoji: '🍜' },
  { kind: 'Reise', emoji: '🧳' },
  { kind: 'Spiel', emoji: '🎲' },
  { kind: 'Buch', emoji: '📚' },
  { kind: 'Sonstiges', emoji: '✨' },
];
const kindEmoji = (k: string) => KINDS.find(x => x.kind === k)?.emoji ?? '✨';

function Stars({ value, onRate, color, label }: { value: number | null; onRate?: (n: number) => void; color: string; label: string }) {
  return (
    <div className="flex items-center gap-0.5" role={onRate ? 'radiogroup' : undefined} aria-label={label}>
      {[1, 2, 3, 4, 5].map(n => {
        const filled = value !== null && n <= value;
        return onRate ? (
          <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} Sterne`} onClick={() => onRate(n)} className="p-0.5">
            <Star size={14} className={filled ? color : 'text-gray-300'} fill={filled ? 'currentColor' : 'none'} />
          </button>
        ) : (
          <Star key={n} size={11} className={filled ? color : 'text-gray-300'} fill={filled ? 'currentColor' : 'none'} />
        );
      })}
    </div>
  );
}

export default function WatchlistPanel({ profile, role, showToast }: PanelProps) {
  const [items, setItems] = useState<WatchItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kindFilter, setKindFilter] = useState<WatchKind | 'Alle'>('Alle');
  const [title, setTitle] = useState('');
  const [kind, setKind] = useState<WatchKind>('Film');
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<WatchItem | null>(null);

  const myself: Partner = me(role);

  const load = useCallback(async () => {
    setError(null);
    try {
      setItems(await featuresApi.listWatch());
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const replace = (updated: WatchItem) => setItems(prev => prev.map(x => (x.id === updated.id ? updated : x)));

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    try {
      const created = await featuresApi.addWatch(title.trim(), kind, myself);
      setItems(prev => [created, ...prev]);
      setTitle('');
      showToast(`${kindEmoji(kind)} Auf die Merkliste gesetzt`);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const setStatus = async (item: WatchItem, status: 'todo' | 'done') => {
    try {
      replace(await featuresApi.updateWatch(item.id, { status }));
      if (picked?.id === item.id) setPicked(null);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const rate = async (item: WatchItem, rating: number) => {
    try {
      replace(await featuresApi.updateWatch(item.id, { rating_partner: myself, rating }));
      showToast(`${rating} ⭐ vergeben`);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const remove = async (item: WatchItem) => {
    if (!window.confirm(`"${item.title}" von der Merkliste löschen?`)) return;
    try {
      await featuresApi.deleteWatch(item.id);
      setItems(prev => prev.filter(x => x.id !== item.id));
      if (picked?.id === item.id) setPicked(null);
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const visible = items.filter(x => kindFilter === 'Alle' || x.kind === kindFilter);
  const todo = visible.filter(x => x.status === 'todo');
  const done = visible.filter(x => x.status === 'done');

  const pickRandom = () => {
    if (todo.length === 0) return;
    // nicht zweimal hintereinander dasselbe ziehen, wenn es Alternativen gibt
    const pool = todo.length > 1 && picked ? todo.filter(x => x.id !== picked.id) : todo;
    setPicked(pool[Math.floor(Math.random() * pool.length)]);
  };

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={() => { setLoading(true); load(); }} />;

  const myRating = (x: WatchItem) => (myself === 'Partner A' ? x.rating_a : x.rating_b);
  const avg = (x: WatchItem) => {
    const r = [x.rating_a, x.rating_b].filter((v): v is number => v !== null);
    return r.length ? r.reduce((a, b) => a + b, 0) / r.length : null;
  };

  return (
    <div className="space-y-3 animate-in">
      <form onSubmit={handleAdd} className="glass-panel rounded-2xl p-3.5 space-y-2">
        <div className="flex gap-2">
          <input className={inputCls} placeholder="Was wollt ihr zusammen erleben?" maxLength={100} value={title} onChange={e => setTitle(e.target.value)} required />
          <button type="submit" disabled={busy} aria-label="Hinzufügen" className={`${primaryBtn} px-3.5 shrink-0`}>
            <Plus size={16} />
          </button>
        </div>
        <div className="flex gap-1.5 overflow-x-auto no-scrollbar">
          {KINDS.map(k => (
            <button
              key={k.kind}
              type="button"
              aria-pressed={kind === k.kind}
              onClick={() => setKind(k.kind)}
              className={`px-2 py-1 rounded-full text-[10px] font-bold border shrink-0 transition-all ${
                kind === k.kind ? 'bg-purple-50 border-purple-400 text-purple-700' : 'border-gray-200 text-gray-500'
              }`}
            >
              {k.emoji} {k.kind}
            </button>
          ))}
        </div>
      </form>

      {/* Filter + Zufall */}
      <div className="flex items-center gap-2">
        <select aria-label="Art filtern" className={`${inputCls} flex-1`} value={kindFilter} onChange={e => { setKindFilter(e.target.value as WatchKind | 'Alle'); setPicked(null); }}>
          <option value="Alle">Alle Arten</option>
          {KINDS.map(k => (
            <option key={k.kind} value={k.kind}>
              {k.emoji} {k.kind}
            </option>
          ))}
        </select>
        <button type="button" onClick={pickRandom} disabled={todo.length === 0} className={`${primaryBtn} px-3 py-2 flex items-center gap-1 shrink-0`}>
          <Shuffle size={13} /> Zufall
        </button>
      </div>

      {picked && (
        <div className="rounded-2xl p-4 text-center text-white gradient-bg animate-pop shadow-md">
          <div className="text-[10px] uppercase tracking-widest font-extrabold text-white/90">Heute dran</div>
          <div className="text-3xl my-1">{kindEmoji(picked.kind)}</div>
          <div className="text-base font-black font-display">{picked.title}</div>
          <div className="flex justify-center gap-2 mt-2.5">
            <button type="button" onClick={() => setStatus(picked, 'done')} className="bg-white/25 hover:bg-white/40 px-3 py-1.5 rounded-xl text-xs font-black">
              Erledigt ✓
            </button>
            <button type="button" onClick={pickRandom} className="bg-white/20 hover:bg-white/30 px-3 py-1.5 rounded-xl text-xs font-black">
              Nochmal 🎲
            </button>
          </div>
        </div>
      )}

      {todo.length === 0 && done.length === 0 ? (
        <EmptyState icon={<Clapperboard size={28} />} text="Die Merkliste ist leer. Filme, Restaurants, Reiseziele ..." />
      ) : (
        <>
          {todo.length > 0 && (
            <div className="space-y-1.5">
              {todo.map(x => (
                <div key={x.id} className="glass-panel rounded-xl p-2.5 flex items-center gap-2.5">
                  <span className="text-lg shrink-0">{kindEmoji(x.kind)}</span>
                  <div className="flex-1 min-w-0">
                    <div className="text-xs font-extrabold text-gray-800 truncate">{x.title}</div>
                    <div className="text-[10px] text-gray-400 font-semibold">
                      {x.kind}
                      {x.added_by ? ` · Idee von ${partnerName(profile, x.added_by)}` : ''}
                    </div>
                  </div>
                  <button type="button" aria-label="Als erledigt markieren" onClick={() => setStatus(x, 'done')} className="text-gray-400 hover:text-emerald-600 p-1 shrink-0">
                    <Check size={15} />
                  </button>
                  <button type="button" aria-label="Löschen" onClick={() => remove(x)} className="text-gray-300 hover:text-rose-500 p-1 shrink-0">
                    <X size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}

          {done.length > 0 && (
            <div className="space-y-1.5">
              <h4 className="text-[11px] font-extrabold text-gray-400 uppercase tracking-wide pt-1">Zusammen erlebt ({done.length})</h4>
              {done.map(x => {
                const average = avg(x);
                return (
                  <div key={x.id} className="glass-panel rounded-xl p-2.5 space-y-1.5">
                    <div className="flex items-center gap-2.5">
                      <span className="text-lg shrink-0">{kindEmoji(x.kind)}</span>
                      <div className="flex-1 min-w-0">
                        <div className="text-xs font-extrabold text-gray-800 truncate">{x.title}</div>
                        {average !== null && <div className="text-[10px] font-bold text-amber-600">Ø {average.toLocaleString('de-DE', { maximumFractionDigits: 1 })} ⭐</div>}
                      </div>
                      <button type="button" aria-label="Wieder auf die Liste" onClick={() => setStatus(x, 'todo')} className="text-gray-300 hover:text-gray-700 p-1 shrink-0">
                        <Undo2 size={13} />
                      </button>
                      <button type="button" aria-label="Löschen" onClick={() => remove(x)} className="text-gray-300 hover:text-rose-500 p-1 shrink-0">
                        <X size={13} />
                      </button>
                    </div>
                    <div className="flex items-center justify-between gap-2 pl-8">
                      <div className="flex items-center gap-1.5">
                        <span className="text-[10px] font-bold text-gray-500">Ich:</span>
                        <Stars value={myRating(x)} onRate={n => rate(x, n)} color="text-amber-500" label="Meine Bewertung" />
                      </div>
                      <div className="flex items-center gap-1 min-w-0">
                        <span className="text-[10px] font-bold text-gray-500 truncate">{partnerName(profile, myself === 'Partner A' ? 'Partner B' : 'Partner A')}:</span>
                        <Stars value={myself === 'Partner A' ? x.rating_b : x.rating_a} color="text-amber-400" label="Bewertung Partner" />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}

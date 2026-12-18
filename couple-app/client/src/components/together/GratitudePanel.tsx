import { useCallback, useEffect, useMemo, useState } from 'react';
import { HandHeart, Lock, X } from 'lucide-react';
import { featuresApi, formatDateDe, isoDate } from '../../featuresApi';
import type { GratitudeEntry } from '../../featuresApi';
import { EmptyState, ErrorState, LoadingState, errMsg, inputCls, me, other, partnerName, primaryBtn } from './shared';
import type { PanelProps } from './shared';

const PROMPTS = [
  'Heute bin ich dir dankbar für ...',
  'Was hat mich heute an dir zum Lächeln gebracht?',
  'Ein kleiner Moment mit dir, den ich nicht vergessen will:',
  'Danke, dass du heute ...',
  'Was ich heute an uns besonders schön fand:',
];

function dayLabel(iso: string, today: string): string {
  if (iso === today) return 'Heute';
  const d = new Date(`${iso}T12:00:00`);
  const t = new Date(`${today}T12:00:00`);
  const diff = Math.round((t.getTime() - d.getTime()) / 86_400_000);
  if (diff === 1) return 'Gestern';
  return d.toLocaleDateString('de-DE', { weekday: 'long', day: '2-digit', month: '2-digit' });
}

export default function GratitudePanel({ profile, role, showToast }: PanelProps) {
  const [entries, setEntries] = useState<GratitudeEntry[]>([]);
  const [streak, setStreak] = useState(0);
  const [serverToday, setServerToday] = useState(isoDate());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);

  const myself = me(role);
  const partner = other(myself);
  // Tagesabhaengiger Impuls, damit nicht jeden Tag derselbe Satz dasteht
  const prompt = PROMPTS[Number(serverToday.replace(/-/g, '')) % PROMPTS.length];

  const load = useCallback(async () => {
    setError(null);
    try {
      const [list, summary] = await Promise.all([featuresApi.listGratitude(), featuresApi.summary()]);
      setEntries(list);
      setStreak(summary.gratitude_streak);
      setServerToday(summary.today);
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
    if (!text.trim()) return;
    setBusy(true);
    try {
      await featuresApi.addGratitude(myself, text.trim());
      setText('');
      showToast('Danke gesagt 💛');
      await load(); // Streak neu berechnen
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (entry: GratitudeEntry) => {
    if (!window.confirm('Eintrag löschen?')) return;
    try {
      await featuresApi.deleteGratitude(entry.id);
      await load();
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const grouped = useMemo(() => {
    const map = new Map<string, GratitudeEntry[]>();
    for (const e of entries) {
      const list = map.get(e.date) ?? [];
      list.push(e);
      map.set(e.date, list);
    }
    return [...map.entries()];
  }, [entries]);

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={() => { setLoading(true); load(); }} />;

  const todays = entries.filter(e => e.date === serverToday);
  const iWroteToday = todays.some(e => e.partner === myself);
  const partnerWroteToday = todays.some(e => e.partner === partner);

  return (
    <div className="space-y-3 animate-in">
      {/* Status */}
      <div className="glass-panel rounded-2xl p-3.5 flex items-center gap-3">
        <div className="text-3xl font-black gradient-text font-display tabular w-14 text-center shrink-0">{streak}</div>
        <div className="flex-1 min-w-0">
          <div className="text-xs font-black text-gray-800">{streak === 1 ? 'Tag' : 'Tage'} am Stück 🔥</div>
          <div className="text-[10px] text-gray-400 font-semibold">an denen ihr beide etwas aufgeschrieben habt</div>
          <div className="flex gap-2 mt-1.5 text-[10px] font-bold">
            <span className={iWroteToday ? 'text-emerald-600' : 'text-gray-400'}>{iWroteToday ? '✓' : '○'} Ich</span>
            <span className={partnerWroteToday ? 'text-emerald-600' : 'text-gray-400'}>
              {partnerWroteToday ? '✓' : '○'} {partnerName(profile, partner)}
            </span>
          </div>
        </div>
      </div>

      <form onSubmit={handleAdd} className="glass-panel rounded-2xl p-3.5 space-y-2">
        <label htmlFor="gratitude-text" className="text-xs font-black text-gray-700 block">
          {prompt}
        </label>
        <textarea
          id="gratitude-text"
          rows={2}
          maxLength={280}
          className={`${inputCls} resize-none letter-text text-sm`}
          value={text}
          onChange={e => setText(e.target.value)}
          required
        />
        <div className="flex items-center justify-between">
          <span className="text-[10px] text-gray-400 tabular">{text.length}/280</span>
          <button type="submit" disabled={busy || !text.trim()} className={`${primaryBtn} px-4 py-1.5`}>
            Aufschreiben 💛
          </button>
        </div>
      </form>

      {grouped.length === 0 ? (
        <EmptyState icon={<HandHeart size={28} />} text="Noch keine Einträge. Fangt heute an!" />
      ) : (
        <div className="space-y-3">
          {grouped.map(([day, list]) => (
            <div key={day} className="space-y-1.5">
              <h4 className="text-[11px] font-extrabold text-gray-400 uppercase tracking-wide capitalize">
                {dayLabel(day, serverToday)} <span className="normal-case font-semibold">· {formatDateDe(day)}</span>
              </h4>
              {list.map(e => {
                const mine = e.partner === myself;
                // Ueberraschung: Partner-Eintrag von heute bleibt verborgen, bis man selbst geschrieben hat
                const hidden = !mine && day === serverToday && !iWroteToday;
                return (
                  <div key={e.id} className={`glass-panel rounded-xl p-3 tint-bar ${e.partner === 'Partner A' ? 'tint-a' : 'tint-b'}`}>
                    <div className="flex items-center justify-between gap-2">
                      <span className={`text-[10px] font-black ${e.partner === 'Partner A' ? 'text-pink-600' : 'text-purple-600'}`}>
                        {partnerName(profile, e.partner)}
                      </span>
                      {mine && (
                        <button type="button" aria-label="Löschen" onClick={() => remove(e)} className="text-gray-300 hover:text-rose-500 p-0.5">
                          <X size={12} />
                        </button>
                      )}
                    </div>
                    {hidden ? (
                      <p className="text-xs text-gray-400 font-semibold flex items-center gap-1.5 mt-1">
                        <Lock size={12} /> Schreib erst deinen Eintrag, dann siehst du diesen.
                      </p>
                    ) : (
                      <p className="letter-text text-sm text-gray-700 mt-0.5 break-words">{e.text}</p>
                    )}
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

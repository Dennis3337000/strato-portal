import { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Download } from 'lucide-react';
import { featuresApi, formatCents, isoDate } from '../../featuresApi';
import type { YearStats } from '../../featuresApi';
import { ErrorState, LoadingState, errMsg, partnerName } from './shared';
import type { PanelProps } from './shared';

/** Anteil A/B als geteilter Balken mit Namen und Zahlen (Identitaet nie nur ueber Farbe). */
function SplitBar({ label, a, b, nameA, nameB }: { label: string; a: number; b: number; nameA: string; nameB: string }) {
  const total = a + b;
  if (total === 0) return null;
  return (
    <div className="glass-panel rounded-2xl p-3 space-y-1.5">
      <div className="text-[11px] font-black text-gray-700">{label}</div>
      <div className="flex h-2.5 gap-[2px]" role="img" aria-label={`${nameA} ${a}, ${nameB} ${b}`}>
        {a > 0 && <div className={`bg-pink-500 ${b > 0 ? 'rounded-l-full' : 'rounded-full'}`} style={{ width: `${(a / total) * 100}%` }} />}
        {b > 0 && <div className={`bg-purple-500 ${a > 0 ? 'rounded-r-full' : 'rounded-full'}`} style={{ width: `${(b / total) * 100}%` }} />}
      </div>
      <div className="flex justify-between text-[10px] font-bold text-gray-600 tabular">
        <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-pink-500" />{nameA}: {a}</span>
        <span className="flex items-center gap-1">{nameB}: {b}<span className="w-2 h-2 rounded-full bg-purple-500" /></span>
      </div>
    </div>
  );
}

export default function YearReview({ profile }: PanelProps) {
  const thisYear = Number(isoDate().slice(0, 4));
  const startYear = profile.start_date ? Math.min(thisYear, Number(profile.start_date.slice(0, 4)) || thisYear) : thisYear - 5;
  const [year, setYear] = useState(thisYear);
  const [stats, setStats] = useState<YearStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (y: number) => {
    setError(null);
    try {
      setStats(await featuresApi.stats(y));
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(year);
  }, [load, year]);

  if (loading && !stats) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={() => { setLoading(true); load(year); }} />;
  if (!stats) return null;

  const nameA = partnerName(profile, 'Partner A');
  const nameB = partnerName(profile, 'Partner B');

  // Jahresbezogene Zahlen
  const yearTiles = [
    { emoji: '📅', value: stats.dates_planned, label: 'Dates geplant' },
    { emoji: '📸', value: stats.photos, label: 'Fotos geteilt' },
    { emoji: '📖', value: stats.memories, label: 'Erinnerungen' },
    { emoji: '💛', value: stats.gratitude_entries, label: 'Mal Danke gesagt' },
    { emoji: '✅', value: stats.tasks_done, label: 'Aufgaben erledigt' },
    { emoji: '💸', value: formatCents(stats.spent_cents), label: 'gemeinsam ausgegeben' },
  ];
  // Diese Zaehler haben kein Datum und gelten fuer die ganze Zeit
  const allTimeTiles = [
    { emoji: '🤗', value: stats.hugs, label: 'Umarmungen' },
    { emoji: '🎬', value: stats.watched_together, label: 'zusammen erlebt' },
    { emoji: '🎟️', value: stats.coupons_redeemed, label: 'Gutscheine eingelöst' },
    { emoji: '💌', value: stats.letters_opened, label: 'Briefe geöffnet' },
    { emoji: '🧠', value: stats.quiz_questions_answered, label: 'Quizfragen' },
    { emoji: '🌍', value: stats.bucket_done, label: 'Wünsche erfüllt' },
  ];

  return (
    <div className="space-y-3 animate-in">
      <div className="rounded-3xl p-5 text-center text-white gradient-bg shadow-md">
        <div className="flex items-center justify-between">
          <button type="button" aria-label="Vorheriges Jahr" disabled={year <= startYear} onClick={() => setYear(y => y - 1)} className="p-1.5 rounded-full hover:bg-white/20 disabled:opacity-30">
            <ChevronLeft size={18} />
          </button>
          <div>
            <div className="text-[10px] uppercase tracking-[0.2em] font-extrabold text-white/90">Unser Jahr</div>
            <div className="text-4xl font-black font-display tabular">{stats.year}</div>
          </div>
          <button type="button" aria-label="Nächstes Jahr" disabled={year >= thisYear} onClick={() => setYear(y => y + 1)} className="p-1.5 rounded-full hover:bg-white/20 disabled:opacity-30">
            <ChevronRight size={18} />
          </button>
        </div>
        <p className="text-xs font-semibold text-white/90 mt-1">
          {nameA} & {nameB}
        </p>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
        {yearTiles.map(t => (
          <div key={t.label} className="glass-panel rounded-2xl p-3">
            <div className="text-lg leading-none">{t.emoji}</div>
            <div className="text-xl font-black text-gray-900 font-display tabular mt-1.5 truncate">{t.value}</div>
            <div className="text-[10px] font-bold text-gray-500">{t.label}</div>
          </div>
        ))}
      </div>

      <SplitBar label="Wer hat mehr erledigt? ✅" a={stats.tasks_done_by['Partner A'] ?? 0} b={stats.tasks_done_by['Partner B'] ?? 0} nameA={nameA} nameB={nameB} />
      <SplitBar label="Wer hat öfter Danke gesagt? 💛" a={stats.gratitude_by['Partner A'] ?? 0} b={stats.gratitude_by['Partner B'] ?? 0} nameA={nameA} nameB={nameB} />

      <div>
        <h4 className="text-[11px] font-extrabold text-gray-400 uppercase tracking-wide mb-1.5">Seit Beginn</h4>
        <div className="grid grid-cols-3 gap-2">
          {allTimeTiles.map(t => (
            <div key={t.label} className="glass-panel rounded-xl p-2.5 text-center">
              <div className="text-base leading-none">{t.emoji}</div>
              <div className="text-base font-black text-gray-900 font-display tabular mt-1">{t.value}</div>
              <div className="text-[9px] font-bold text-gray-500 leading-tight">{t.label}</div>
            </div>
          ))}
        </div>
      </div>

      <a
        href={featuresApi.exportUrl}
        download
        className="glass-panel rounded-xl p-2.5 flex items-center justify-center gap-1.5 text-xs font-extrabold text-gray-600 hover:text-gray-900"
      >
        <Download size={14} /> Komplette Sicherung herunterladen (JSON)
      </a>
    </div>
  );
}

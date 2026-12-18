import { useEffect, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { featuresApi, formatCents } from '../../featuresApi';
import type { HomeSummary } from '../../featuresApi';
import type { ProfileData, UserRole } from '../../types';
import { me, other, partnerName, partnerText } from './shared';
import type { TogetherSection } from './TogetherView';

interface TodayCardProps {
  profile: ProfileData;
  role: UserRole;
  onOpen: (section: TogetherSection) => void;
}

/** Startseiten-Karte: "An diesem Tag", offene Aufgaben, Kasse, Dankbarkeit. Ohne Server bleibt sie einfach weg. */
export default function TodayCard({ profile, role, onOpen }: TodayCardProps) {
  const [summary, setSummary] = useState<HomeSummary | null>(null);

  useEffect(() => {
    let alive = true;
    featuresApi.summary().then(s => alive && setSummary(s)).catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  if (!summary) return null;

  const myself = me(role);
  const partner = other(myself);
  const openMine = (summary.tasks.open_by_assignee[myself] ?? 0) + (summary.tasks.open_by_assignee['Beide'] ?? 0);
  const iWrote = summary.gratitude_today[myself];
  const partnerWrote = summary.gratitude_today[partner];
  const b = summary.balance;

  const row = 'w-full flex items-center gap-2.5 px-3 py-2.5 text-left hover:bg-gray-50 transition-colors';

  return (
    <div className="space-y-2">
      {summary.on_this_day.length > 0 && (
        <button type="button" onClick={() => onOpen('memories')} className="w-full text-left rounded-2xl p-3.5 text-white gradient-bg shadow-md animate-pop">
          <div className="text-[10px] uppercase tracking-widest font-extrabold text-white/90">An diesem Tag ✨</div>
          {summary.on_this_day.slice(0, 3).map((item, i) => (
            <div key={`${item.kind}-${i}`} className="flex items-center gap-2 mt-1.5">
              <span className="text-lg">{item.emoji}</span>
              <span className="text-sm font-black truncate flex-1">{item.title}</span>
              <span className="text-[10px] font-bold text-white/90 shrink-0">
                vor {item.years_ago} {item.years_ago === 1 ? 'Jahr' : 'Jahren'}
              </span>
            </div>
          ))}
        </button>
      )}

      <div className="glass-panel rounded-2xl overflow-hidden divide-y divide-gray-100">
        <button type="button" className={row} onClick={() => onOpen('gratitude')}>
          <span className="text-lg">💛</span>
          <div className="flex-1 min-w-0">
            <div className="text-xs font-extrabold text-gray-800">
              {iWrote ? 'Du hast heute Danke gesagt' : 'Wofür bist du heute dankbar?'}
            </div>
            <div className="text-[10px] font-semibold text-gray-400 truncate">
              {partnerWrote ? `${partnerName(profile, partner)} hat schon geschrieben` : `${partnerName(profile, partner)} noch nicht`}
              {summary.gratitude_streak > 0 ? ` · 🔥 ${summary.gratitude_streak} Tage Serie` : ''}
            </div>
          </div>
          <ChevronRight size={15} className="text-gray-300 shrink-0" />
        </button>

        <button type="button" className={row} onClick={() => onOpen('tasks')}>
          <span className="text-lg">✅</span>
          <div className="flex-1 min-w-0">
            <div className="text-xs font-extrabold text-gray-800">
              {openMine === 0 ? 'Keine offenen Aufgaben für dich' : `${openMine} ${openMine === 1 ? 'Aufgabe' : 'Aufgaben'} für dich`}
            </div>
            <div className="text-[10px] font-semibold text-gray-400 truncate">
              {summary.tasks.overdue > 0 ? <span className="text-rose-600">{summary.tasks.overdue} überfällig</span> : summary.tasks.next[0] ? `Als Nächstes: ${summary.tasks.next[0].title}` : 'Alles erledigt 🎉'}
            </div>
          </div>
          <ChevronRight size={15} className="text-gray-300 shrink-0" />
        </button>

        <button type="button" className={row} onClick={() => onOpen('expenses')}>
          <span className="text-lg">💸</span>
          <div className="flex-1 min-w-0">
            {b.amount_cents > 0 && b.owed_by ? (
              <div className="text-xs font-extrabold text-gray-800 truncate">
                <span className={partnerText(b.owed_by)}>{partnerName(profile, b.owed_by)}</span> schuldet {formatCents(b.amount_cents)}
              </div>
            ) : (
              <div className="text-xs font-extrabold text-gray-800">Kasse ist ausgeglichen</div>
            )}
            <div className="text-[10px] font-semibold text-gray-400">Haushaltskasse</div>
          </div>
          <ChevronRight size={15} className="text-gray-300 shrink-0" />
        </button>
      </div>
    </div>
  );
}

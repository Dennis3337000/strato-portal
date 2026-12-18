import { BookHeart, Clapperboard, HandHeart, ListChecks, Trophy, Wallet } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import ExpensesPanel from './ExpensesPanel';
import TasksPanel from './TasksPanel';
import WatchlistPanel from './WatchlistPanel';
import GratitudePanel from './GratitudePanel';
import MemoriesPanel from './MemoriesPanel';
import YearReview from './YearReview';
import type { PanelProps } from './shared';

export type TogetherSection = 'tasks' | 'expenses' | 'watch' | 'gratitude' | 'memories' | 'review';

const SECTIONS: { id: TogetherSection; label: string; icon: LucideIcon; hint: string }[] = [
  { id: 'tasks', label: 'Aufgaben', icon: ListChecks, hint: 'Wer macht was, mit Routinen' },
  { id: 'expenses', label: 'Kasse', icon: Wallet, hint: 'Gemeinsame Ausgaben fair teilen' },
  { id: 'watch', label: 'Merkliste', icon: Clapperboard, hint: 'Filme, Restaurants, Reisen' },
  { id: 'gratitude', label: 'Danke', icon: HandHeart, hint: 'Jeden Tag ein kleines Danke' },
  { id: 'memories', label: 'Geschichte', icon: BookHeart, hint: 'Eure Meilensteine als Zeitleiste' },
  { id: 'review', label: 'Rückblick', icon: Trophy, hint: 'Euer Jahr in Zahlen' },
];

interface TogetherViewProps extends PanelProps {
  section: TogetherSection;
  onSectionChange: (s: TogetherSection) => void;
}

export default function TogetherView({ section, onSectionChange, ...panel }: TogetherViewProps) {
  const active = SECTIONS.find(s => s.id === section) ?? SECTIONS[0];

  return (
    <div className="space-y-3 pb-3 animate-in w-full max-w-full overflow-hidden">
      <div>
        <h2 className="text-base font-black text-gray-800">Wir zwei</h2>
        <p className="text-xs text-gray-400 font-medium">{active.hint}</p>
      </div>

      <div className="grid grid-cols-3 sm:grid-cols-6 gap-1.5" role="tablist" aria-label="Bereiche">
        {SECTIONS.map(s => {
          const Icon = s.icon;
          const isActive = s.id === section;
          return (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => onSectionChange(s.id)}
              className={`flex flex-col items-center gap-0.5 py-2 rounded-2xl text-[10px] font-black transition-all border ${
                isActive ? 'gradient-bg text-white border-transparent shadow-xs' : 'bg-white border-gray-100 text-gray-500 hover:text-gray-800'
              }`}
            >
              <Icon size={16} />
              <span className="truncate max-w-full px-1">{s.label}</span>
            </button>
          );
        })}
      </div>

      {/* key: beim Partnerwechsel Formulare zuruecksetzen */}
      <div role="tabpanel" key={`${section}-${panel.role}`}>
        {section === 'tasks' && <TasksPanel {...panel} />}
        {section === 'expenses' && <ExpensesPanel {...panel} />}
        {section === 'watch' && <WatchlistPanel {...panel} />}
        {section === 'gratitude' && <GratitudePanel {...panel} />}
        {section === 'memories' && <MemoriesPanel {...panel} />}
        {section === 'review' && <YearReview {...panel} />}
      </div>
    </div>
  );
}

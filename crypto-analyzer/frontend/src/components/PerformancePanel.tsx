import React, { useEffect, useState } from 'react';
import { BotPerformance, PerformanceGroup } from '../types';
import { getServerBotPerformance } from '../binanceService';

const fmt = (v: number | null | undefined, digits = 2, suffix = ''): string =>
  v === null || v === undefined ? '–' : `${v.toFixed(digits)}${suffix}`;

const signed = (v: number | null | undefined, suffix = ' USDT'): string =>
  v === null || v === undefined ? '–' : `${v >= 0 ? '+' : ''}${v.toFixed(2)}${suffix}`;

const Stat: React.FC<{ label: string; value: string; tone?: 'good' | 'bad' | 'neutral'; hint?: string }> = ({
  label, value, tone = 'neutral', hint
}) => (
  <div className="perf-stat" title={hint}>
    <div className="perf-stat-label">{label}</div>
    <div className={`perf-stat-value ${tone}`}>{value}</div>
  </div>
);

const GroupTable: React.FC<{ title: string; rows?: PerformanceGroup[] }> = ({ title, rows }) => {
  if (!rows || rows.length === 0) return null;
  return (
    <div className="perf-group">
      <div className="perf-group-title">{title}</div>
      {rows.slice(0, 8).map((r) => (
        <div key={r.key} className="perf-group-row">
          <span className="perf-group-key">{r.key}</span>
          <span className="perf-group-meta">{r.trades}× · {r.win_rate_pct}%</span>
          <span className={`perf-group-pnl ${r.pnl_usdt >= 0 ? 'good' : 'bad'}`}>{signed(r.pnl_usdt, '')}</span>
        </div>
      ))}
    </div>
  );
};

const EquityLine: React.FC<{ points: Array<{ t: number; equity: number }> }> = ({ points }) => {
  if (points.length < 2) return null;
  const w = 600;
  const h = 90;
  const ys = points.map((p) => p.equity);
  const min = Math.min(...ys);
  const max = Math.max(...ys);
  const span = max - min || 1;
  const path = points
    .map((p, i) => `${i === 0 ? 'M' : 'L'}${((i / (points.length - 1)) * w).toFixed(1)},${(h - ((p.equity - min) / span) * (h - 8) - 4).toFixed(1)}`)
    .join(' ');
  const up = points[points.length - 1].equity >= points[0].equity;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="perf-equity" preserveAspectRatio="none" role="img" aria-label="Kapitalkurve">
      <path d={path} fill="none" stroke={up ? '#00e676' : '#ff3860'} strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
};

export const PerformancePanel: React.FC = () => {
  const [perf, setPerf] = useState<BotPerformance | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => getServerBotPerformance().then((p) => alive && setPerf(p));
    load();
    const id = window.setInterval(load, 30000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  if (!perf) return <div className="empty-positions-box">Lade Kennzahlen …</div>;
  if (!perf.total_trades) return <div className="empty-positions-box">{perf.message ?? 'Noch keine abgeschlossenen Trades.'}</div>;

  const pf = perf.profit_factor;
  const edge =
    perf.win_rate_pct !== undefined && perf.breakeven_win_rate_pct != null
      ? perf.win_rate_pct - perf.breakeven_win_rate_pct
      : null;

  return (
    <div className="tab-content-area perf-panel">
      <div className="perf-note">
        Alle Werte netto nach Gebühren ({fmt(perf.fee_pct_per_side, 3)} % je Seite, Exit-Modus: {perf.exit_mode}).
        Profit-Faktor &gt; 1 und positiver Erwartungswert = Strategie verdient; darunter verliert sie auf Dauer.
      </div>
      <div className="perf-grid">
        <Stat label="Netto-PnL" value={signed(perf.net_pnl_usdt)} tone={(perf.net_pnl_usdt ?? 0) >= 0 ? 'good' : 'bad'} />
        <Stat label="Profit-Faktor" value={fmt(pf)} tone={pf != null && pf >= 1 ? 'good' : 'bad'} hint="Summe Gewinne / Summe Verluste" />
        <Stat label="Erwartung / Trade" value={signed(perf.expectancy_usdt)} tone={(perf.expectancy_usdt ?? 0) >= 0 ? 'good' : 'bad'} />
        <Stat label="Trefferquote" value={fmt(perf.win_rate_pct, 1, ' %')} hint={`Break-even bei ${fmt(perf.breakeven_win_rate_pct, 1, ' %')}`} />
        <Stat label="Vorsprung zur Break-even-Quote" value={edge === null ? '–' : `${edge >= 0 ? '+' : ''}${edge.toFixed(1)} Pkt`} tone={edge !== null && edge >= 0 ? 'good' : 'bad'} />
        <Stat label="Ø Gewinn / Ø Verlust" value={`${fmt(perf.avg_win_usdt)} / ${fmt(perf.avg_loss_usdt)}`} hint={`Payoff ${fmt(perf.payoff_ratio)}`} />
        <Stat label="Max. Drawdown" value={`${fmt(perf.max_drawdown_usdt)} (${fmt(perf.max_drawdown_pct, 2, ' %')})`} tone="bad" />
        <Stat label="Gebühren gesamt" value={fmt(perf.total_fees_usdt)} />
        <Stat label="Längste Verlustserie" value={String(perf.worst_loss_streak ?? '–')} />
        <Stat label="Längste Gewinnserie" value={String(perf.best_win_streak ?? '–')} />
        <Stat label="Ø Haltedauer" value={perf.avg_hold_minutes != null ? `${perf.avg_hold_minutes.toFixed(0)} Min` : '–'} />
        <Stat label="Trades" value={String(perf.total_trades)} />
      </div>
      {perf.equity_curve && <EquityLine points={perf.equity_curve} />}
      <div className="perf-groups">
        <GroupTable title="Nach Coin" rows={perf.by_coin} />
        <GroupTable title="Nach Setup" rows={perf.by_setup} />
        <GroupTable title="Nach Exit-Grund" rows={perf.by_exit_reason} />
      </div>
    </div>
  );
};

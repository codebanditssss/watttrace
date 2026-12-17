import { Link, useLocation } from 'react-router-dom';
import { BarChart3, Factory, FileText, Palette, UserRound, Wrench, Zap } from 'lucide-react';
import { useStore } from '../app/store';
import { usePreferences } from '../app/preferences';
import { cn } from '../lib/utils';

const STEPS = [
  { path: '/plant', label: 'Plant', icon: Factory },
  { path: '/waste', label: 'Waste', icon: Zap },
  { path: '/fix', label: 'Fix', icon: Wrench },
  { path: '/report', label: 'Report', icon: BarChart3 },
  { path: '/passport', label: 'Passport', icon: FileText },
];

export default function StepNav() {
  const { pathname } = useLocation();
  const { upload } = useStore();
  const { profile, setAppearanceOpen } = usePreferences();

  return (
    <nav
      aria-label="Main navigation"
      className="step-nav fixed bottom-4 left-1/2 z-30 flex w-[calc(100%-1.5rem)] max-w-[650px] -translate-x-1/2 items-center justify-between gap-0.5 rounded-2xl border border-slate-200 bg-white/95 p-1.5 shadow-[0_10px_30px_-12px_rgba(15,23,42,0.25)] backdrop-blur"
    >
      {STEPS.map((s, i) => {
        const active = pathname === s.path;
        const enabled = i === 0 || Boolean(upload);
        const Icon = s.icon;
        const cls = cn(
          'flex min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-xl px-1 py-1.5 text-[10px] font-medium transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none sm:flex-row sm:gap-1.5 sm:text-[12px]',
          active ? 'primary-action' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
          !enabled && 'pointer-events-none opacity-40',
        );
        const inner = (
          <>
            <Icon className="size-4 shrink-0" aria-hidden />
            {s.label}
          </>
        );
        return enabled ? (
          <Link key={s.path} to={s.path} className={cls} aria-current={active ? 'page' : undefined}>
            {inner}
          </Link>
        ) : (
          <span key={s.path} className={cls} aria-disabled>
            {inner}
          </span>
        );
      })}
      <Link to="/profile" aria-label={profile ? 'Your local profile' : 'Local demo sign-in'} aria-current={pathname === '/profile' ? 'page' : undefined} className={cn('flex min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-xl px-1 py-1.5 text-[10px] font-medium focus-visible:ring-2 focus-visible:ring-slate-400 sm:flex-row sm:gap-1.5 sm:text-[12px]', pathname === '/profile' ? 'primary-action' : 'text-slate-600 hover:bg-slate-100')}>
        <UserRound className="size-4 shrink-0" aria-hidden /><span>Profile</span>
      </Link>
      <button type="button" aria-label="Appearance settings" onClick={() => setAppearanceOpen(true)} className="flex min-h-11 min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-xl px-1 py-1.5 text-[10px] font-medium text-slate-600 hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-slate-400 sm:flex-row sm:gap-1.5 sm:text-[12px]">
        <Palette className="size-4 shrink-0" aria-hidden /><span>Style</span>
      </button>
    </nav>
  );
}

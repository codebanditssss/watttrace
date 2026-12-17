import { Link, useLocation } from 'react-router-dom';
import { Factory, FileText, Wrench, Zap } from 'lucide-react';
import { useStore } from '../app/store';
import { cn } from '../lib/utils';

const STEPS = [
  { path: '/plant', label: 'Plant', icon: Factory },
  { path: '/waste', label: 'Waste', icon: Zap },
  { path: '/fix', label: 'Fix', icon: Wrench },
  { path: '/passport', label: 'Passport', icon: FileText },
];

export default function StepNav() {
  const { pathname } = useLocation();
  const { upload } = useStore();
  if (pathname === '/') return null;

  return (
    <nav
      aria-label="Steps"
      className="fixed bottom-5 left-1/2 z-30 flex -translate-x-1/2 items-center gap-1 rounded-full border border-slate-200 bg-white/95 p-1 shadow-[0_10px_30px_-12px_rgba(15,23,42,0.25)] backdrop-blur"
    >
      {STEPS.map((s, i) => {
        const active = pathname === s.path;
        const enabled = i === 0 || Boolean(upload);
        const Icon = s.icon;
        const cls = cn(
          'flex h-9 items-center gap-1.5 rounded-full px-3 text-[13px] font-medium transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400 focus-visible:outline-none',
          active ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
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
    </nav>
  );
}

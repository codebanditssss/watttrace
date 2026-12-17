import { Link, useLocation } from 'react-router-dom';
import { motion, useMotionValueEvent, useScroll } from 'framer-motion';
import { useState } from 'react';
import {
  ArrowUpRight,
  ChartNoAxesColumn,
  Factory,
  FileText,
  Moon,
  SlidersHorizontal,
  Sun,
  UserRound,
  Zap,
  X,
} from 'lucide-react';
import * as Dialog from '@radix-ui/react-dialog';
import { useStore } from '../app/store';
import { usePreferences } from '../app/preferences';
import { Wordmark } from './shared';
import { Button } from './ui/button';
import Copilot from './Copilot';

const steps = [
  { path: '/plant', label: 'Plant', icon: Factory },
  { path: '/waste', label: 'Waste', icon: Zap },
  { path: '/fix', label: 'Simulator', icon: SlidersHorizontal },
  { path: '/report', label: 'Report', icon: ChartNoAxesColumn },
  { path: '/passport', label: 'Passport', icon: FileText },
];

export default function StepNav() {
  const { pathname } = useLocation();
  const { upload } = useStore();
  const { profile, appearance, setAppearanceOpen } = usePreferences();
  const home = pathname === '/';
  const { scrollY } = useScroll();
  const [scrolled, setScrolled] = useState(false);
  useMotionValueEvent(scrollY, 'change', (y) => setScrolled(y > 40));
  return (
    <header className={`mast ${home ? 'home-mast' : ''} ${scrolled ? 'scrolled' : ''}`}>
      <div className="frame mast-inner">
        <Link to="/" aria-label="WattTrace home">
          <Wordmark />
        </Link>
        {home ? (
          <nav className="home-nav" aria-label="Main navigation">
            <a href="#how">How it works</a>
            <a href="/WattTrace-example.pdf" target="_blank" rel="noreferrer">
              Sample report <ArrowUpRight size={14} />
            </a>
            <Link to="/profile">{profile ? 'Profile' : 'Log in'}</Link>
          </nav>
        ) : (
          <nav className="step-nav" aria-label="Main navigation">
            {steps.map(({ path, icon: Icon, label }) => (
              <Link
                key={path}
                to={path}
                aria-current={pathname === path ? 'page' : undefined}
                title={!upload && path !== '/plant' ? `Load plant data to open ${label}` : label}
              >
                {pathname === path && (
                  <motion.span
                    className="active-step"
                    layoutId="active-step"
                    transition={{ type: 'spring', duration: 0.35, bounce: 0 }}
                  />
                )}
                <Icon size={16} aria-hidden />
                {label}
              </Link>
            ))}
          </nav>
        )}
        <div className="utilities">
          <Copilot />
          {!home && (
            <>
              <Button
                variant="ghost"
                size="icon"
                className="style-button"
                aria-label="Appearance settings"
                title="Appearance settings"
                onClick={() => setAppearanceOpen(true)}
              >
                {appearance.mode === 'light' ? <Sun /> : <Moon />}
              </Button>
              <Button asChild className="login-button" variant="outline">
                <Link to="/profile" aria-label={profile ? 'Your profile' : 'Log in to local profile'}>
                  {profile ? (
                    <>
                      <UserRound /> Profile
                    </>
                  ) : (
                    <>
                      Log in <UserRound />
                    </>
                  )}
                </Link>
              </Button>
            </>
          )}
          {home && (
            <Dialog.Root>
              <Dialog.Trigger className="menu-circle" aria-label="Open menu">
                <i />
                <i />
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Overlay className="navigation-shade fixed inset-0 z-40 bg-black/20 backdrop-blur-sm" />
                <Dialog.Content aria-describedby={undefined} className="navigation-sheet fixed z-50">
                  <Dialog.Title className="sr-only">Navigation</Dialog.Title>
                  <Dialog.Close aria-label="Close menu" className="menu-circle ml-auto">
                    <X size={18} />
                  </Dialog.Close>
                  {steps.map(({ path, label }, i) => (
                    <Dialog.Close asChild key={path}>
                      <Link to={path}>
                        <small>0{i + 1}</small> {label} <ArrowUpRight />
                      </Link>
                    </Dialog.Close>
                  ))}
                  <Dialog.Close asChild>
                    <Link to="/profile">
                      <small>06</small> {profile ? 'Profile' : 'Log in'} <ArrowUpRight />
                    </Link>
                  </Dialog.Close>
                  <Dialog.Close asChild>
                    <button onClick={() => setAppearanceOpen(true)}>
                      <small>07</small> Appearance <Sun />
                    </button>
                  </Dialog.Close>
                </Dialog.Content>
              </Dialog.Portal>
            </Dialog.Root>
          )}
        </div>
      </div>
    </header>
  );
}

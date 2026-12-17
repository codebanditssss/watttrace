import { Link, useLocation } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowUpRight, ChartNoAxesColumn, Factory, FileText, Moon, SlidersHorizontal, Sun, UserRound, Zap } from 'lucide-react';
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
  return (
    <header className="mast">
      <div className="frame mast-inner">
        <Link to="/" aria-label="WattTrace home"><Wordmark /></Link>
        {home ? (
          <nav className="home-nav" aria-label="Main navigation">
            <a href="#how">How it works</a>
            <a href="/WattTrace-example.pdf" target="_blank" rel="noreferrer">Sample report <ArrowUpRight size={14} /></a>
            <a href="#faq">FAQ</a>
          </nav>
        ) : (
          <nav className="step-nav" aria-label="Main navigation">
            {steps.map(({ path, icon: Icon, label }) => (
              <Link key={path} to={path} aria-current={pathname === path ? 'page' : undefined}
                title={!upload && path !== '/plant' ? `Load plant data to open ${label}` : label}>
                {pathname === path && <motion.span className="active-step" layoutId="active-step" transition={{ type: 'spring', duration: 0.35, bounce: 0 }} />}
                <Icon size={16} aria-hidden />{label}
              </Link>
            ))}
          </nav>
        )}
        <div className="utilities">
          <Copilot />
          <Button variant="ghost" size="icon" className="style-button" aria-label="Appearance settings" title="Appearance settings" onClick={() => setAppearanceOpen(true)}>
            {appearance.mode === 'light' ? <Sun /> : <Moon />}
          </Button>
          <Button asChild className="login-button" variant={home ? 'default' : 'outline'}>
            <Link to="/profile" aria-label={profile ? 'Your profile' : 'Log in to local profile'}>
              {profile ? <><UserRound /> Profile</> : <>Log in {home ? <ArrowUpRight /> : <UserRound />}</>}
            </Link>
          </Button>
        </div>
      </div>
    </header>
  );
}

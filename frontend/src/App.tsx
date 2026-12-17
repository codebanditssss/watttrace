import { lazy, Suspense, useEffect, useLayoutEffect, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { MotionConfig, motion, useReducedMotion } from 'framer-motion';
import Lenis from 'lenis';
import 'lenis/dist/lenis.css';
import { StoreProvider, useStore } from './app/store';
import { TooltipProvider } from './components/ui/tooltip';
import StepNav from './components/StepNav';
import { PageSpinner } from './components/shared';
import Landing from './pages/Landing';
import Plant from './pages/Plant';
import Profile from './pages/Profile';
import { PreferencesProvider } from './app/preferences';
import AppearanceSettings from './components/AppearanceSettings';

const Waste = lazy(() => import('./pages/Waste'));
const Report = lazy(() => import('./pages/Report'));
const Fix = lazy(() => import('./pages/Fix'));
const Passport = lazy(() => import('./pages/Passport'));

function RequireUpload({ children }: { children: ReactNode }) {
  const { upload, restoring } = useStore();
  const location = useLocation();
  if (!upload) {
    if (restoring) return <PageSpinner label="Restoring session" />;
    return <Navigate to="/plant" replace state={{ from: location.pathname }} />;
  }
  return <Suspense fallback={<PageSpinner label="Opening workspace" />}>{children}</Suspense>;
}

function RoutedPages() {
  const location = useLocation();
  const reduced = useReducedMotion();
  useEffect(() => {
    if (reduced) return;
    const scroll = new Lenis({
      autoRaf: true,
      lerp: 0.16,
      anchors: true,
      allowNestedScroll: true,
      prevent: el => el.matches('[role="dialog"], [role="listbox"], [data-lenis-prevent]') || document.body.hasAttribute('data-scroll-locked'),
    });
    return () => scroll.destroy();
  }, [reduced]);
  useLayoutEffect(() => {
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [location.pathname, location.hash]);
  return (
      <motion.div
        className={location.pathname === '/' ? 'home' : `workspace page-${location.pathname.slice(1)}`}
        key={location.pathname}
        initial={{ opacity: 0, y: 5 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: 'spring', bounce: 0, duration: 0.34 }}
      >
        <Routes location={location}>
          <Route path="/" element={<Landing />} />
          <Route path="/plant" element={<Plant />} />
          <Route path="/waste" element={<RequireUpload><Waste /></RequireUpload>} />
          <Route path="/fix" element={<RequireUpload><Fix /></RequireUpload>} />
          <Route path="/report" element={<RequireUpload><Report /></RequireUpload>} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/passport" element={<RequireUpload><Passport /></RequireUpload>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </motion.div>
  );
}

function Shell() {
  return (
    <div className="app-shell min-h-dvh text-slate-800">
      <StepNav />
      <RoutedPages />
      <AppearanceSettings />
    </div>
  );
}

export default function App() {
  return (
    <PreferencesProvider>
      <TooltipProvider delayDuration={200}>
        <StoreProvider>
          <MotionConfig reducedMotion="user"><Shell /></MotionConfig>
        </StoreProvider>
      </TooltipProvider>
    </PreferencesProvider>
  );
}

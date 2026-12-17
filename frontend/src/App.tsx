import { useEffect, type ReactNode } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import { StoreProvider, useStore } from './app/store';
import { TooltipProvider } from './components/ui/tooltip';
import StepNav from './components/StepNav';
import Copilot from './components/Copilot';
import { PageSpinner } from './components/shared';
import Landing from './pages/Landing';
import Plant from './pages/Plant';
import Waste from './pages/Waste';
import Fix from './pages/Fix';
import Passport from './pages/Passport';

function RequireUpload({ children }: { children: ReactNode }) {
  const { upload, restoring } = useStore();
  const location = useLocation();
  if (!upload) {
    if (restoring) return <PageSpinner label="Restoring session" />;
    return <Navigate to="/plant" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

function RoutedPages() {
  const location = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [location.pathname]);
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.div
        key={location.pathname}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -6 }}
        transition={{ duration: 0.18, ease: 'easeOut' }}
      >
        <Routes location={location}>
          <Route path="/" element={<Landing />} />
          <Route path="/plant" element={<Plant />} />
          <Route path="/waste" element={<RequireUpload><Waste /></RequireUpload>} />
          <Route path="/fix" element={<RequireUpload><Fix /></RequireUpload>} />
          <Route path="/passport" element={<RequireUpload><Passport /></RequireUpload>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </motion.div>
    </AnimatePresence>
  );
}

function Shell() {
  return (
    <div className="min-h-dvh bg-slate-50 text-slate-800">
      <RoutedPages />
      <StepNav />
      <Copilot />
    </div>
  );
}

export default function App() {
  return (
    <TooltipProvider delayDuration={200}>
      <StoreProvider>
        <Shell />
      </StoreProvider>
    </TooltipProvider>
  );
}

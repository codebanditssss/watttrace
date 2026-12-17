import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowRight, FileUp, LoaderCircle } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Wordmark } from '../components/shared';
import { useStore } from '../app/store';

const rise = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0 },
};
const t = (delay: number) => ({ duration: 0.35, ease: 'easeOut' as const, delay });

export default function Landing() {
  const { loadDemo } = useStore();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  const startDemo = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await loadDemo();
      navigate('/waste');
    } catch {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center px-6 pt-16 pb-36">
      <motion.div {...rise} transition={t(0)}>
        <Wordmark />
      </motion.div>
      <motion.h1
        {...rise}
        transition={t(0.06)}
        className="mt-6 max-w-[760px] text-center text-[36px] leading-[1.1] font-semibold tracking-[-0.03em] text-slate-900 sm:text-[56px]"
      >
        See where your factory wastes electricity.
      </motion.h1>
      <motion.p {...rise} transition={t(0.12)} className="mt-5 max-w-[640px] text-center text-base leading-relaxed text-slate-600 sm:text-lg">
        Upload meter data. Find waste. See the fix and monthly savings.
      </motion.p>
      <motion.div {...rise} transition={t(0.18)} className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <Button size="lg" onClick={startDemo} disabled={busy}>
          {busy ? <LoaderCircle className="animate-spin" /> : <ArrowRight />}
          {busy ? 'Loading…' : 'Load sample plant'}
        </Button>
        <Button size="lg" variant="outline" asChild>
          <Link to="/plant">
            <FileUp />
            Upload your data
          </Link>
        </Button>
      </motion.div>
      <motion.p {...rise} transition={t(0.24)} className="mt-8 text-center text-[13px] text-slate-500">
        Works with the meter readings you already have. No new hardware.
      </motion.p>
      <Link to="/profile" className="mt-4 text-xs text-slate-500 underline underline-offset-4">Optional local demo sign-in</Link>
    </div>
  );
}

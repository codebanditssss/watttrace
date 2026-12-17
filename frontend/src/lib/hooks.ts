import { useEffect, useRef, useState } from 'react';
import { animate } from 'framer-motion';

/**
 * Animate a displayed number toward `target` with framer-motion.
 * A setTimeout fallback forces the final value in hidden tabs where rAF never fires.
 */
export function useAnimatedNumber(target: number, enabled: boolean, duration = 0.4): number {
  const [value, setValue] = useState(enabled ? target : 0);
  const prev = useRef(enabled ? target : 0);
  useEffect(() => {
    if (!enabled) return;
    const from = prev.current;
    if (from === target) return;
    const controls = animate(from, target, {
      duration,
      ease: [0.2, 0.8, 0.2, 1],
      onUpdate: (v) => setValue(v),
      onComplete: () => {
        prev.current = target;
      },
    });
    const fallback = window.setTimeout(() => {
      setValue(target);
      prev.current = target;
    }, duration * 1000 + 250);
    return () => {
      controls.stop();
      window.clearTimeout(fallback);
      prev.current = target;
    };
  }, [target, enabled, duration]);
  return enabled ? value : 0;
}

import { useEffect, useRef, useState } from 'react';
import { animate, useReducedMotion } from 'framer-motion';

/**
 * Animate a displayed number toward `target` with framer-motion.
 * A setTimeout fallback forces the final value in hidden tabs where rAF never fires.
 */
export function useAnimatedNumber(target: number, enabled: boolean, duration = 0.4): number {
  const [value, setValue] = useState(enabled ? target : 0);
  const prev = useRef(enabled ? target : 0);
  const reduced = useReducedMotion();
  useEffect(() => {
    if (!enabled || reduced) return;
    const from = prev.current;
    if (from === target) return;
    const controls = animate(from, target, {
      duration,
      ease: [0.2, 0.8, 0.2, 1],
      onUpdate: (v) => {
        prev.current = v;
        setValue(v);
      },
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
    };
  }, [target, enabled, duration, reduced]);
  return enabled ? reduced ? target : value : 0;
}

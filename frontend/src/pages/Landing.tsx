import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion';
import {
  ArrowDown,
  ArrowDownRight,
  ArrowUpRight,
  ArrowUp,
  ArrowRight,
  Plus,
  Upload,
  Pause,
  Play,
  Moon,
  SlidersHorizontal,
  Sun,
} from 'lucide-react';
import { useStore } from '../app/store';
import { usePreferences } from '../app/preferences';
import { Wordmark } from '../components/shared';
import Sculpture from '../components/Sculpture';
import { Button } from '../components/ui/button';

const faq = [
  [
    'Do I need new hardware?',
    'No. Upload a CSV with at least seven days of 15-minute or hourly readings. Include timestamps, grid kWh, tonnes produced and either power factor or reactive energy. Add diesel litres if you use a generator.',
  ],
  [
    'How does the AI find waste?',
    'An XGBoost model learns expected electricity use from the plant’s own data. Emvera flags periods of unusually high consumption. SHAP explains what influenced the model, not what physically caused a spike.',
  ],
  [
    'Where do the estimates come from?',
    'The sample uses a South Korean steel plant’s meter readings, synthetic production and diesel data, and an Indian tariff. Costs depend on the selected state. Verify estimates against your bill before making changes.',
  ],
  [
    'What can I share with a buyer?',
    'Export a Carbon Passport with diesel and grid emissions per tonne. You can include a simulated plan for comparison. This is a model estimate, not a certified filing.',
  ],
];

function Sound() {
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState(false);
  const toggle = async () => {
    const a = audio.current!;
    a.volume = 0.48;
    if (!a.paused) return a.pause();
    try {
      await a.play();
      setError(false);
    } catch {
      setError(true);
    }
  };
  return (
    <>
      <audio
        ref={audio}
        src="/tide.mp3"
        loop
        preload="none"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
      />
      <button className="sound" aria-pressed={playing} onClick={toggle}>
        <span>
          {[7, 14, 21, 10, 16, 8].map((h, i) => (
            <i key={i} style={{ height: h, animationDelay: `${-0.16 * i}s` }} />
          ))}
        </span>
        {error ? 'Retry sound' : `Sound ${playing ? 'on' : 'off'}`}
      </button>
    </>
  );
}

function Water({ source }: { source: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    const context = canvas.getContext('2d');
    if (!context) return;
    const image = new Image();
    image.src = source;
    let frame = 0,
      last = 0;
    const render = (now: number) => {
      frame = requestAnimationFrame(render);
      if (now - last < 45 || !image.naturalWidth) return;
      last = now;
      const h = image.height * 0.19;
      const t = now / 1000;
      for (let row = 0; row < canvas.height; row += 2) {
        const depth = row / canvas.height;
        const drift = Math.sin(row * 0.43 + t * 1.6) + Math.cos(row * 0.15 - t * 1.25);
        context.drawImage(
          image,
          0,
          image.height - h + depth * h,
          image.width,
          (h * 2) / canvas.height,
          drift * depth * 2 - 5,
          row,
          canvas.width + 10,
          2,
        );
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(frame);
      if (entry.isIntersecting) frame = requestAnimationFrame(render);
    });
    observer.observe(canvas);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [source]);
  return <canvas className="water" ref={ref} width={1500} height={210} aria-hidden />;
}

export default function Landing() {
  const { loadDemo, upload, restoring } = useStore();
  const { appearance, lakeImage, setAppearance, setAppearanceOpen } = usePreferences();
  const night = appearance.mode === 'dark';
  const viewLabel = night ? 'Day view' : 'Night view';
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const navigate = useNavigate();
  const reduced = useReducedMotion();
  const [paused, setPaused] = useState(false);
  const still = paused || reduced;
  const hero = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: hero, offset: ['start start', 'end start'] });
  const zoom = useTransform(scrollYProgress, [0, 1], [1, 1.24]);
  const lift = useTransform(scrollYProgress, [0, 1], ['0%', '36%']);
  const x = useSpring(0, { stiffness: 60, damping: 18 });
  const y = useSpring(0, { stiffness: 60, damping: 18 });
  const open = async (investigate = false) => {
    if (busy || restoring) return;
    setBusy(true);
    setFailed(false);
    try {
      if (!upload) await loadDemo();
      navigate(investigate ? '/waste?investigate=1' : '/waste');
    } catch {
      setBusy(false);
      setFailed(true);
    }
  };
  const failure = failed && <p role="alert">Couldn’t open the sample plant. Please try again.</p>;
  return (
    <main className={still ? 'no-drift' : ''} id="top">
      <section
        className="portal"
        ref={hero}
        onPointerMove={(e) => {
          if (still || e.pointerType !== 'mouse') return;
          x.set((e.clientX / innerWidth - 0.5) * 26);
          y.set((e.clientY / innerHeight - 0.5) * 17);
        }}
      >
        <motion.div className="world" style={still ? {} : { scale: zoom, y: lift }}>
          <motion.div className="landscape" style={still ? {} : { x, y }}>
            {!still && <Water key={lakeImage} source={lakeImage} />}
            <div className="turbines" aria-hidden>
              {[1, 2, 3].map((i) => (
                <i key={i}>
                  <b>
                    <s />
                    <s />
                    <s />
                  </b>
                </i>
              ))}
            </div>
            <Sculpture paused={paused} />
            <span className="float-metal orb-one" />
            <span className="float-metal orb-two" />
            <span className="float-metal orb-three" />
            <div className="dust" aria-hidden>
              {Array.from({ length: 22 }, (_, i) => (
                <i
                  key={i}
                  style={{
                    top: `${(i * 73) % 96}%`,
                    left: `${(i * 37) % 99}%`,
                    animationDelay: `-${i * 1.9}s`,
                    width: 3 + (i % 6),
                    height: 4 + (i % 7),
                  }}
                />
              ))}
            </div>
          </motion.div>
        </motion.div>
        <motion.div
          className="portal-copy"
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: 'spring', duration: 0.72, bounce: 0 }}
        >
          <p>Industrial energy intelligence</p>
          <h1>
            <em>Make every</em> watt count.
          </h1>
          <p>
            Find wasted electricity, test savings and track carbon
            <br className="hidden sm:block" /> with the meter readings you already have.
          </p>
          <div className="portal-actions">
            <Button onClick={() => open()} disabled={busy || restoring}>
              {busy || restoring ? 'Opening…' : upload ? 'Open workspace' : 'Explore sample plant'} <ArrowDownRight />
            </Button>
            <Button asChild variant="outline">
              <Link to="/plant">
                <Upload /> Upload CSV
              </Link>
            </Button>
          </div>
          {failure}
        </motion.div>
        <div className="portal-tools">
          <Sound />
          <a href="#how" className="discover" aria-label="Scroll to how it works">
            <ArrowDown size={21} />
          </a>
          <div>
            <button
              className="glass view-switch"
              aria-label={viewLabel}
              title={viewLabel}
              onClick={() => setAppearance({ ...appearance, mode: night ? 'light' : 'dark' })}
            >
              {night ? <Sun size={17} /> : <Moon size={17} />}
              <span>{viewLabel}</span>
            </button>
            {!reduced && (
              <button
                className="glass"
                aria-label={paused ? 'Resume motion' : 'Pause motion'}
                title={paused ? 'Resume motion' : 'Pause motion'}
                onClick={() => setPaused(!paused)}
              >
                {paused ? <Play size={15} /> : <Pause size={15} />}
              </button>
            )}
            <button
              className="glass"
              aria-label="Appearance settings"
              title="Appearance settings"
              onClick={() => setAppearanceOpen(true)}
            >
              <SlidersHorizontal size={17} />
            </button>
          </div>
        </div>
      </section>
      <section className="story" id="how">
        <div>
          <p className="folio">01 / AI investigation</p>
          <h2>
            What’s driving <br />
            <em>the spikes?</em>
          </h2>
          <p>
            Compare the most expensive waste events at your plant. See which factors repeatedly moved the model’s
            estimate and where to start checking.
          </p>
          <Button onClick={() => open(true)} disabled={busy || restoring}>
            {busy ? 'Opening…' : upload ? 'Investigate my plant' : 'Investigate the sample'} <ArrowRight />
          </Button>
          {failure}
        </div>
        <Sculpture form="wave" paused={paused} />
      </section>
      <section className="story exports">
        <div>
          <p className="folio">02 / Savings simulator</p>
          <h2>
            Change the plan.
            <br />
            <em>See the impact.</em>
          </h2>
          <p>
            Shift demand, adjust power factor or cut diesel use. Compare the monthly bill and emissions, then share a
            one-page Carbon Passport.
          </p>
          <Button asChild>
            <a href="/Emvera-example.pdf" target="_blank" rel="noreferrer">
              View sample report <ArrowUpRight />
            </a>
          </Button>
        </div>
        <div className="factory-stage">
          <img src="/factory.webp" alt="Miniature model of a steel plant" loading="lazy" />
        </div>
      </section>
      <section className="frame faq" id="faq">
        <div>
          <h2>
            Good to <em>know.</em>
          </h2>
          <a
            className="mt-6 inline-flex items-center gap-2 underline underline-offset-4"
            href="/Emvera-template.csv"
            download
          >
            Download CSV template <ArrowDown size={16} />
          </a>
        </div>
        <div>
          {faq.map(([q, a]) => (
            <details key={q}>
              <summary>
                {q} <Plus />
              </summary>
              <p>{a}</p>
            </details>
          ))}
        </div>
      </section>
      <footer className="frame">
        <div className="signature">
          <Wordmark />
          <span>emission + environment</span>
        </div>
        <a href="#top">
          Back to top <ArrowUp size={16} />
        </a>
      </footer>
    </main>
  );
}

import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { ArrowDownToLine, ArrowRight, ArrowUpRight, CirclePlus, FileUp, IndianRupee, LoaderCircle, Zap } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Wordmark } from '../components/shared';
import { useStore } from '../app/store';

const stages = [
  { image: 'meter', title: 'Upload meter data', text: 'Start with a week of readings, production volumes and your state tariff.', link: '/WattTrace-template.csv', action: 'Download CSV template', icon: ArrowDownToLine },
  { image: 'savings', title: 'Find and fix waste', text: 'Compare actual use with expected load. Test changes to see monthly savings in rupees.', link: '/fix', action: 'Explore simulator', icon: ArrowRight },
  { image: 'passport', title: 'Report your impact', text: 'Share a consumption report or a Carbon Passport showing emissions per tonne.', link: '/WattTrace-example.pdf', action: 'View sample report', icon: ArrowUpRight },
];
const questions = [
  ['Do I need to install new hardware?', 'No. Use the 15-minute or hourly readings from your existing meter. The CSV template includes example rows you can replace with your own.'],
  ['What should my CSV include?', 'Include at least seven days of timestamps, electricity use in kWh, tonnes produced and either reactive energy in kVArh or power factor. Add diesel litres if you run a generator.'],
  ['How are savings estimated?', 'WattTrace compares measured consumption against a model trained on your plant’s readings. It prices excess use under the selected state tariff. Estimates are not guaranteed savings or a utility invoice.'],
  ['What is a Carbon Passport?', 'A one-page PDF showing diesel and grid emissions per tonne of output. Save a scenario in the simulator to compare your baseline with a proposed change. It is an estimate, not a certified filing.'],
];

function FactoryModel() {
  return (
    <motion.figure className="factory-model" initial={{ y: 10, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ type: 'spring', duration: 0.55, bounce: 0 }}>
      <img fetchPriority="high" src="/factory.webp" alt="Isometric model of a metal factory" width="1500" height="1097" />
      <div className="reading load"><Zap size={15} /> 3,080 kWh <span>waste</span></div>
      <div className="reading cost"><IndianRupee size={15} /> 30,951<span>/month</span></div>
      <figcaption>Fig. 01 &nbsp; / &nbsp; Sample plant · Pune, IN</figcaption>
    </motion.figure>
  );
}

export default function Landing() {
  const { loadDemo, upload, restoring } = useStore();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const open = async (path: string) => {
    if (busy || restoring) return;
    if (upload) return navigate(path);
    setBusy(true);
    setFailed(false);
    try {
      await loadDemo();
      navigate(path);
    } catch {
      setBusy(false);
      setFailed(true);
    }
  };
  return (
    <main>
      <div className="hero-wrap">
        <div className="frame hero">
          <div className="hero-copy">
            <p className="eyebrow"><span className="signal" /> Industrial energy intelligence</p>
            <h1>See where your <br />factory wastes <br /><em>electricity.</em></h1>
            <p className="intro">Turn meter readings into a clear picture of energy waste, monthly savings and carbon emissions.</p>
            <div className="actions">
              <Button size="lg" onClick={() => open('/waste')} disabled={busy || restoring}>
                {busy || restoring ? <><LoaderCircle className="animate-spin" /> Loading…</> : <>{upload ? 'Open workspace' : 'Explore sample plant'} <ArrowRight /></>}
              </Button>
              <Button size="lg" variant="outline" asChild><Link to="/plant"><FileUp /> Upload CSV</Link></Button>
            </div>
            {failed && <p role="alert" className="mt-3 text-sm text-red-700">Couldn’t load the sample. Please try again.</p>}
          </div>
          <FactoryModel />
        </div>
      </div>
      <section className="frame process" id="how" aria-labelledby="process-title">
        <h2 id="process-title" className="eyebrow">How it works</h2>
        <div className="stages">
          {stages.map(({ image, title, text, link, action, icon: Icon }, index) => (
            <article key={image}>
              <img src={`/${image}.webp`} alt="" />
              <div>
                <span className="step-index">0{index + 1}</span>
                <h3>{title}</h3>
                <p>{text}</p>
                {link === '/fix' ?
                  <button disabled={busy || restoring} onClick={() => open(link)}>{action} <Icon /></button> :
                  <a href={link} download={link.endsWith('.csv')} target="_blank" rel="noreferrer">{action} <Icon /></a>}
                {failed && index === 1 && <p className="text-red-700">Couldn’t load the sample. Try again.</p>}
              </div>
            </article>
          ))}
        </div>
      </section>
      <section className="frame faq" id="faq">
        <h2>Frequently asked<br />questions</h2>
        <div>
          {questions.map(([q, a]) => (
            <details key={q}><summary>{q}<CirclePlus /></summary><p>{a}</p></details>
          ))}
        </div>
      </section>
      <footer className="frame"><Wordmark /><Link to="/plant">Add a plant <ArrowRight size={16} /></Link></footer>
    </main>
  );
}

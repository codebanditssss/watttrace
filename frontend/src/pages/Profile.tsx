import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { Palette, Fingerprint } from 'lucide-react';
import { usePreferences } from '../app/preferences';
import { useStore } from '../app/store';
import { Button } from '../components/ui/button';
import { Wordmark } from '../components/shared';
import { Card } from '../components/ui/card';
import { Input } from '../components/ui/input';

export default function Profile() {
  const { profile, saveProfile, setAppearanceOpen, storageError } = usePreferences();
  const { upload } = useStore();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [plant, setPlant] = useState('');
  const [role, setRole] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !email.trim()) return;
    saveProfile({ name: name.trim(), email: email.trim(), plant: plant.trim(), role: role.trim() });
    setName(''); setEmail(''); setPlant(''); setRole('');
  };
  return <main className="identity">
    <div className="id-card" aria-hidden>
      <div><Wordmark /><Fingerprint strokeWidth={1.1}/></div>
      <div><strong>{profile?.name || name.trim() || 'Guest'}</strong><small>{profile?.role || role || 'Local profile'}</small></div>
    </div>
    <Card className="p-6 sm:p-8">
    <h1>{profile ? 'Your' : 'Local'} <em className="display">{profile ? 'profile' : 'sign-in'}</em></h1>
    <p className="mt-3 text-sm leading-relaxed text-slate-600">Prefill plant setup on this device. This profile is visible to anyone using this browser and isn’t a protected account.</p>
    {profile ? <div className="mt-6">
      <dl className="space-y-4 text-sm">
        {[['Name', profile.name], ['Email', profile.email], ['Plant', profile.plant || 'Not provided'], ['Role', profile.role || 'Not provided']].map(([label, value]) => <div key={label}><dt className="text-xs text-slate-500">{label}</dt><dd className="mt-1 break-words font-medium text-slate-900">{value}</dd></div>)}
      </dl>
      <Button asChild className="mt-6 w-full"><Link to={upload ? '/waste' : '/plant'}>Open workspace</Link></Button>
      <Button variant="outline" className="mt-3 w-full" onClick={() => saveProfile(null)}>Sign out</Button>
    </div> : <form onSubmit={submit} className="mt-6 space-y-4">
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Name</span><Input aria-label="Name" required maxLength={100} autoComplete="name" value={name} onChange={e => setName(e.target.value)} /></label>
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Email</span><Input aria-label="Email" required type="email" maxLength={254} autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} /></label>
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Plant (optional)</span><Input aria-label="Plant (optional)" maxLength={150} autoComplete="organization" value={plant} onChange={e => setPlant(e.target.value)} /></label>
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Role (optional)</span><Input aria-label="Role (optional)" maxLength={100} autoComplete="organization-title" value={role} onChange={e => setRole(e.target.value)} /></label>
      <Button type="submit" size="lg" className="w-full" disabled={!name.trim() || !email.trim()}>Save local profile</Button>
      <Button variant="ghost" className="w-full" asChild><Link to={upload ? '/waste' : '/plant'}>Continue without signing in</Link></Button>
    </form>}
    {storageError && <p role="status" className="mt-4 text-xs text-amber-700">{storageError}</p>}
    {profile && <p className="mt-3 text-xs text-slate-500">Sign out removes only this local profile, not plant data or appearance settings.</p>}
    </Card>
    <Button variant="ghost" className="mt-4 w-full" onClick={() => setAppearanceOpen(true)}><Palette /> Appearance settings</Button>
  </main>;
}

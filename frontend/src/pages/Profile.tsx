import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Palette, UserRound } from 'lucide-react';
import { usePreferences } from '../app/preferences';
import { Wordmark } from '../components/shared';
import { Button } from '../components/ui/button';
import { Card } from '../components/ui/card';
import { Input } from '../components/ui/input';

export default function Profile() {
  const { profile, saveProfile, setAppearanceOpen, storageError } = usePreferences();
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
  return <main className="mx-auto min-h-dvh w-full max-w-[520px] px-6 pt-12 pb-40">
    <Link to="/" className="mb-6 inline-flex items-center gap-1.5 text-xs text-slate-500"><ArrowLeft className="size-3.5" /> Home</Link>
    <div><Wordmark /></div>
    <h1 className="mt-5 text-2xl font-semibold text-slate-900">{profile ? 'Your profile' : 'Local demo sign-in'}</h1>
    <p className="mt-2 text-sm text-slate-600">Local profile — saved on this device</p>
    <p className="mt-2 text-xs leading-relaxed text-slate-500">Optional, with no password. This is not a secure account or server authentication. Anyone using this browser can see these details. All tools work without signing in.</p>
    {profile ? <Card className="mt-6 p-5">
      <UserRound className="mb-4 size-6 text-slate-500" />
      <dl className="space-y-4 text-sm">
        {[['Name', profile.name], ['Email', profile.email], ['Plant', profile.plant || 'Not provided'], ['Role', profile.role || 'Not provided']].map(([label, value]) => <div key={label}><dt className="text-xs text-slate-500">{label}</dt><dd className="mt-1 break-words font-medium text-slate-900">{value}</dd></div>)}
      </dl>
      <Button variant="outline" className="mt-6 w-full" onClick={() => saveProfile(null)}>Sign out</Button>
    </Card> : <form onSubmit={submit} className="mt-6 space-y-4">
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Name</span><Input required maxLength={100} autoComplete="name" value={name} onChange={e => setName(e.target.value)} /></label>
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Email</span><Input required type="email" maxLength={254} autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} /></label>
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Plant (optional)</span><Input maxLength={150} autoComplete="organization" value={plant} onChange={e => setPlant(e.target.value)} /></label>
      <label className="block space-y-1.5 text-xs text-slate-600"><span>Role (optional)</span><Input maxLength={100} autoComplete="organization-title" value={role} onChange={e => setRole(e.target.value)} /></label>
      <Button type="submit" className="w-full">Save local profile</Button>
      <Button variant="ghost" className="w-full" asChild><Link to="/plant">Continue without signing in</Link></Button>
    </form>}
    {storageError && <p role="status" className="mt-4 text-xs text-amber-700">{storageError}</p>}
    <Button variant="outline" className="mt-5 w-full" onClick={() => setAppearanceOpen(true)}><Palette /> Appearance settings</Button>
    {profile && <p className="mt-3 text-xs text-slate-500">Sign out removes only this local profile, not plant data or appearance settings.</p>}
  </main>;
}

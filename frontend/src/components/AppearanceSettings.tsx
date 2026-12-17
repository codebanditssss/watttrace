import * as Dialog from '@radix-ui/react-dialog';
import { Moon, Sun, X } from 'lucide-react';
import { usePreferences, type Appearance } from '../app/preferences';
import { Button } from './ui/button';

const GROUPS: { key: keyof Appearance; label: string; options: { value: string; label: string }[] }[] = [
  { key: 'theme', label: 'Colour theme', options: [{ value: 'slate', label: 'Ember' }, { value: 'emerald', label: 'Forest' }, { value: 'amber', label: 'Amber' }] },
  { key: 'mode', label: 'Appearance', options: [{ value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }] },
  { key: 'texture', label: 'Texture pack', options: [{ value: 'plain', label: 'Plain' }, { value: 'grid', label: 'Grid' }, { value: 'dots', label: 'Dots' }, { value: 'hatch', label: 'Hatch' }] },
  { key: 'fontSize', label: 'Font size', options: [{ value: 'small', label: 'Small' }, { value: 'default', label: 'Default' }, { value: 'large', label: 'Large' }] },
];

export default function AppearanceSettings() {
  const { appearance, setAppearance, appearanceOpen, setAppearanceOpen, storageError } = usePreferences();
  return <Dialog.Root open={appearanceOpen} onOpenChange={setAppearanceOpen}>
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-50 bg-black/50 backdrop-blur-[2px]" />
      <Dialog.Content className="fixed top-1/2 left-1/2 z-50 max-h-[90dvh] w-[calc(100%-2rem)] max-w-[420px] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl focus:outline-none">
        <Dialog.Title className="pr-8 text-lg font-semibold">Appearance</Dialog.Title>
        <Dialog.Description className="mt-1 text-xs text-slate-500">Changes preview instantly and stay on this device.</Dialog.Description>
        <div className="mt-6 space-y-5">
          {GROUPS.map(group => <fieldset key={group.key}>
            <legend className="mb-2 text-sm font-medium">{group.label}</legend>
            <div className="grid auto-cols-fr grid-flow-col gap-2">
              {group.options.map(option => <label key={option.value} className="cursor-pointer">
                <input type="radio" className="peer sr-only" name={`appearance-${group.key}`} value={option.value} checked={appearance[group.key] === option.value} onChange={() => setAppearance({ ...appearance, [group.key]: option.value })} />
                <span className={`appearance-choice flex min-h-11 items-center justify-center gap-1.5 rounded-lg border border-slate-200 py-2 text-xs peer-focus-visible:ring-2 peer-focus-visible:ring-slate-400 ${group.key === 'texture' ? 'flex-col' : ''}`}>
                  {group.key === 'theme' && <span className="size-3 rounded-full" style={{ background: option.value === 'slate' ? '#ee5016' : option.value === 'amber' ? '#bf7300' : '#07875b' }} />}
                  {group.key === 'mode' && (option.value === 'light' ? <Sun size={16} /> : <Moon size={16} />)}
                  {group.key === 'texture' && <span className={`texture-swatch swatch-${option.value} h-8 w-3/4 rounded border border-slate-200 bg-white`} />}
                  {group.key === 'fontSize' && <span aria-hidden style={{ fontSize: `${option.value === 'small' ? 12 : option.value === 'large' ? 18 : 15}px` }}>A</span>}
                  {option.label}
                </span>
              </label>)}
            </div>
          </fieldset>)}
        </div>
        {storageError && <p role="status" className="mt-4 text-xs text-amber-700">{storageError}</p>}
        <Dialog.Close asChild><Button className="mt-6 w-full">Done</Button></Dialog.Close>
        <Dialog.Close asChild><Button variant="ghost" size="icon" aria-label="Close appearance settings" className="absolute top-4 right-4"><X /></Button></Dialog.Close>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

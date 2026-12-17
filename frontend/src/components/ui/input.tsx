import { Input as KumoInput, type InputProps } from '@cloudflare/kumo/components/input';

export function Input(props: InputProps) {
  return <KumoInput size="lg" className="w-full text-sm" {...props} />;
}

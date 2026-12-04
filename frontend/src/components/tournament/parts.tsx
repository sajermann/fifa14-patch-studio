import type { ReactNode } from 'react'
import { Field } from '@/components/common/form'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { useI18n } from '@/i18n'
import { cn } from '@/lib/utils'

/** One of a few options shown as cards (the "from scratch / copy" pair of the New dialogs, for more of them). */
export function Choices<T extends string>({ value, options, onChange, className }: { value: T | undefined; options: { value: T; label: string; hint?: string; disabled?: boolean }[]; onChange: (v: T) => void; className?: string }) {
  return (
    <div className={cn('grid gap-2 sm:grid-cols-3', className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          disabled={o.disabled}
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn('rounded-md border p-2 text-left text-sm disabled:opacity-50', value === o.value ? 'border-primary bg-primary/5' : 'enabled:hover:bg-muted/50')}
        >
          <span className="block font-medium">{o.label}</span>
          {o.hint && <span className="block text-xs text-muted-foreground">{o.hint}</span>}
        </button>
      ))}
    </div>
  )
}

/** A labeled select. */
export function Choice({ label, hint, value, options, onChange, className }: { label: string; hint?: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void; className?: string }) {
  return (
    <Field label={label} hint={hint} className={className}>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger className="w-full" aria-label={label}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  )
}

/** One game, or home and away. */
export function Legs({ label, value, onChange }: { label: string; value: 1 | 2; onChange: (v: 1 | 2) => void }) {
  const { t } = useI18n()
  return (
    <Choice
      label={label}
      value={String(value)}
      onChange={(v) => onChange(v === '2' ? 2 : 1)}
      options={[
        { value: '1', label: t('tournament.legs1') },
        { value: '2', label: t('tournament.legs2') },
      ]}
    />
  )
}

/** A switch with its label and what it does. */
export function Toggle({ label, hint, checked, onChange }: { label: ReactNode; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <Switch checked={checked} onCheckedChange={onChange} className="mt-0.5" />
      <span className="text-sm">
        <span className="block font-medium">{label}</span>
        {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
      </span>
    </label>
  )
}

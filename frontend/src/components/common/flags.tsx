import { useId } from 'react'
import type { Lang } from '@/i18n'

/** A language's flag the size of an icon (16x16, the flag 16x12 in the middle), for the language picker. */
export function LangFlag({ lang }: { lang: Lang }) {
  const clip = useId()
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true">
      <defs>
        <clipPath id={clip}>
          <rect y={2} width={16} height={12} rx={1.5} />
        </clipPath>
      </defs>
      <g clipPath={`url(#${clip})`}>{lang === 'pt-BR' ? <Brazil /> : <UnitedStates />}</g>
    </svg>
  )
}

function Brazil() {
  return (
    <>
      <rect y={2} width={16} height={12} fill="#009c3b" />
      <polygon points="8,3.3 14.6,8 8,12.7 1.4,8" fill="#ffdf00" />
      <circle cx={8} cy={8} r={2.7} fill="#002776" />
    </>
  )
}

function UnitedStates() {
  const stripe = 12 / 13
  return (
    <>
      <rect y={2} width={16} height={12} fill="#ffffff" />
      {Array.from({ length: 7 }, (_, i) => (
        <rect key={i} y={2 + i * 2 * stripe} width={16} height={stripe} fill="#b22234" />
      ))}
      <rect y={2} width={7} height={stripe * 7} fill="#3c3b6e" />
    </>
  )
}

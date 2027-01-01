import { TriangleAlert } from 'lucide-react'
import { Component, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { translate } from '@/i18n'

/** Keeps an error inside the part of the screen that has it: the rest goes on working. `what`: a 3D preview or a whole
 * page (the menu stays); another `resetKey` (the item or address shown) starts clean. Reloading is the way out: a part that failed to load is not asked for again by itself. */
export class ErrorBoundary extends Component<{ what: 'preview' | 'page'; resetKey?: string | number; children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidUpdate(before: { resetKey?: string | number }) {
    if (this.state.error && before.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div role="alert" className="flex size-full min-h-40 flex-col items-center justify-center gap-3 p-4 text-center">
        <TriangleAlert className="size-6 text-amber-600 dark:text-amber-300" />
        <p className="text-sm text-muted-foreground">{translate(this.props.what === 'preview' ? 'error.preview' : 'error.page')}</p>
        <p className="max-w-full font-mono text-xs wrap-anywhere text-muted-foreground">{error.message}</p>
        <Button variant="outline" size="sm" onClick={() => window.location.reload()}>
          {translate('error.reload')}
        </Button>
      </div>
    )
  }
}

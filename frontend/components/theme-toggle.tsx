'use client'

import { Moon, Sun } from 'lucide-react'
import { useTheme } from 'next-themes'
import { Button, type ButtonProps } from '@/components/ui/button'

interface ThemeToggleProps extends ButtonProps {
  showLabel?: boolean
}

/** Switches between light and dark. The choice is remembered in this browser. */
export function ThemeToggle({ showLabel = false, ...button }: ThemeToggleProps) {
  const { resolvedTheme, setTheme } = useTheme()
  const isDark = resolvedTheme === 'dark'
  const Icon = isDark ? Sun : Moon
  const label = isDark ? 'Light mode' : 'Dark mode'

  return (
    <Button
      type="button"
      variant="ghost"
      aria-label={label}
      title={label}
      onClick={() => setTheme(isDark ? 'light' : 'dark')}
      {...button}
    >
      <Icon size={18} className="shrink-0" />
      {showLabel && <span className="ml-3">{label}</span>}
    </Button>
  )
}

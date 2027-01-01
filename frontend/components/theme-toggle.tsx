'use client'

import { Moon, Sun } from 'lucide-react'
import { useTheme } from 'next-themes'
import { Button, type ButtonProps } from '@/components/ui/button'

/** Switches between light and dark. The choice is remembered in this browser. */
export function ThemeToggle(button: ButtonProps) {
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
      <Icon size={18} />
    </Button>
  )
}

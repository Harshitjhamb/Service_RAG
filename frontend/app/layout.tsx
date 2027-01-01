import type { Metadata } from 'next'
import { Hanken_Grotesk, Literata } from 'next/font/google'
import './globals.css'
import { AuthGate } from '@/components/auth/auth-gate'
import { Providers } from '@/components/providers'
import { Toaster } from 'react-hot-toast'

const sans = Hanken_Grotesk({ subsets: ['latin'], variable: '--font-sans' })
const serif = Literata({ subsets: ['latin'], style: ['normal', 'italic'], variable: '--font-serif' }) // made for reading books

export const metadata: Metadata = {
  title: 'Service_RAG',
  description: 'Ask a long PDF a question and see the pages the answer comes from.',
  icons: { icon: '/favicon.svg' },
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en" className={`${sans.variable} ${serif.variable}`} suppressHydrationWarning>
      <body className="font-sans antialiased">
        <Providers>
          <AuthGate>{children}</AuthGate>
          <Toaster
            position="bottom-right"
            toastOptions={{
              className: '',
              duration: 4000,
              style: {
                background: 'hsl(var(--popover))',
                color: 'hsl(var(--foreground))',
                border: '1px solid hsl(var(--border))',
              },
              success: {
                iconTheme: {
                  primary: 'hsl(var(--primary))',
                  secondary: 'hsl(var(--primary-foreground))',
                },
              },
              error: {
                iconTheme: {
                  primary: 'hsl(var(--destructive))',
                  secondary: 'hsl(var(--destructive-foreground))',
                },
              },
            }}
          />
        </Providers>
      </body>
    </html>
  )
}
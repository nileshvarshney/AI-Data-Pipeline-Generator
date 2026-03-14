import type { Config } from 'tailwindcss'

export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        background: '#f3f7fb',
        foreground: '#0f1d2f',
        card: '#ffffff',
        muted: '#5f6b7d',
        border: '#d8e2ef',
        primary: '#0b5fa5',
        success: '#0f766e',
        warning: '#a16207',
        danger: '#b42318',
      },
      boxShadow: {
        panel: '0 14px 32px rgba(15, 29, 47, 0.09)',
      },
      borderRadius: {
        xl2: '1rem',
      },
    },
  },
  plugins: [],
} satisfies Config

import React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '../../lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center rounded-xl px-4 py-2 text-sm font-semibold transition-all disabled:opacity-60 disabled:cursor-not-allowed',
  {
    variants: {
      variant: {
        default: 'bg-primary text-white hover:bg-[#0a4f8a] shadow-sm',
        secondary: 'bg-slate-700 text-white hover:bg-slate-800',
        ghost: 'bg-white text-foreground border border-border hover:bg-slate-50',
        success: 'bg-success text-white hover:bg-teal-800',
        danger: 'bg-danger text-white hover:bg-red-800',
      },
    },
    defaultVariants: { variant: 'default' },
  },
)

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, ...props }: ButtonProps) {
  return <button className={cn(buttonVariants({ variant }), className)} {...props} />
}

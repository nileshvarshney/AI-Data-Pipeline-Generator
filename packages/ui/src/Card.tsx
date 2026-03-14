import type { ReactNode } from 'react';

type CardProps = {
  title: string;
  children: ReactNode;
};

export function Card({ title, children }: CardProps) {
  return (
    <section
      style={{
        border: '1px solid #d7dee8',
        borderRadius: '12px',
        padding: '1rem',
        background: '#ffffff',
        boxShadow: '0 4px 14px rgba(14, 30, 37, 0.08)',
      }}
    >
      <h3 style={{ marginTop: 0, marginBottom: '0.75rem' }}>{title}</h3>
      {children}
    </section>
  );
}

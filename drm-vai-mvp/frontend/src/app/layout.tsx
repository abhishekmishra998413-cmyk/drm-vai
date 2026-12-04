import './globals.css';
import type { Metadata } from 'next';
export const metadata: Metadata = { title: 'DRM VAI | Academic Intelligence', description: 'Your SPPU engineering study workspace.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}

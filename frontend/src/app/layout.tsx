import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = { title: 'MoveAgent | Command Center', applicationName: 'MoveAgent', description: 'Private placement intelligence and concierge operations.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}

import { redirect } from 'next/navigation';
import ConfigStatus from '@/components/ConfigStatus';
import Dashboard from '@/components/Dashboard';
import { configStatus, emailAllowed, publicConfig } from '@/lib/env.ts';
import { currentUser } from '@/lib/server/auth.ts';

export const dynamic = 'force-dynamic';

export default async function Home() {
  const status = configStatus();
  const pub = publicConfig();
  if (!status.ok || !pub) return <ConfigStatus missing={status.missing} />;
  const user = await currentUser();
  if (!user) redirect('/login');
  if (!emailAllowed(user.email)) redirect('/login?error=forbidden');
  return <Dashboard email={user.email ?? ''} supabaseUrl={pub.url} supabaseAnonKey={pub.anonKey} />;
}

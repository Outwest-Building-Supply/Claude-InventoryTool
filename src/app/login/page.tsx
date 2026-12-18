import ConfigStatus from '@/components/ConfigStatus';
import LoginForm from '@/components/LoginForm';
import { missingEnv, PUBLIC_ENV, publicConfig } from '@/lib/env.ts';

export const dynamic = 'force-dynamic';

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const pub = publicConfig();
  if (!pub) return <ConfigStatus missing={missingEnv(process.env, PUBLIC_ENV)} />;
  const { error } = await searchParams;
  return <LoginForm supabaseUrl={pub.url} supabaseAnonKey={pub.anonKey} forbidden={error === 'forbidden'} />;
}

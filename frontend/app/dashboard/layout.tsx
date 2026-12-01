"use client"

import { useAuth } from '../lib/auth';
import { useRouter, usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import Link from 'next/link';

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const { user, token, isLoading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);

  useEffect(() => {
    if (!isLoading && !token) {
      router.push('/login');
    }
  }, [token, isLoading, router]);

  if (isLoading || !token) {
    return <div className="min-h-screen bg-background flex items-center justify-center">Loading...</div>;
  }

  const navItems = [
    { name: 'My Files', path: '/dashboard', icon: '📁' },
    { name: 'Upload', path: '/dashboard/upload', icon: '⬆️' },
    { name: 'Personal Profile', path: '/dashboard/profile', icon: '👤' },
    { name: 'Key Management & Sharing', path: '/dashboard/sharing', icon: '🔑' },
    { name: 'Shared With Me', path: '/dashboard/shared', icon: '📨' },
    { name: 'Digital Signature', path: '/dashboard/digital_signature', icon: '✍️' },
  ];

  return (
    <div className="min-h-screen bg-background flex">
      {/* Sidebar - Desktop */}
      <aside className="hidden md:flex flex-col w-64 shrink-0 bg-dark-800 border-r border-slate-700">
        <div className="p-4 border-b border-slate-700">
          <h2 className="text-xl font-bold flex items-center gap-2">🛡️ SecureVault</h2>
        </div>
        
        <nav className="flex-1 p-4 space-y-2">
          {navItems.map((item) => (
            <Link 
              key={item.path} 
              href={item.path}
              className={`flex items-center gap-3 px-4 py-3 rounded-lg transition-colors ${
                pathname === item.path 
                  ? 'bg-primary-600/20 text-primary-400 border border-primary-500/30' 
                  : 'text-slate-400 hover:bg-dark-900 hover:text-foreground'
              }`}
            >
              <span>{item.icon}</span>
              {item.name}
            </Link>
          ))}
        </nav>
      </aside>

      {/* Mobile Sidebar Drawer */}
      {isSidebarOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="fixed inset-0 bg-black/70" onClick={() => setIsSidebarOpen(false)} />
          <aside className="relative z-10 flex flex-col w-64 bg-dark-800 border-r border-slate-700">
            <div className="p-4 border-b border-slate-700 flex items-center justify-between">
              <h2 className="text-xl font-bold flex items-center gap-2">🛡️ SecureVault</h2>
              <button onClick={() => setIsSidebarOpen(false)} className="text-slate-400 hover:text-white px-2 py-1">✕</button>
            </div>
            <nav className="flex-1 p-4 space-y-2">
              {navItems.map((item) => (
                <Link
                  key={item.path}
                  href={item.path}
                  onClick={() => setIsSidebarOpen(false)}
                  className={`flex items-center gap-3 px-4 py-3 rounded-lg transition-colors ${
                    pathname === item.path
                      ? 'bg-primary-600/20 text-primary-400 border border-primary-500/30'
                      : 'text-slate-400 hover:bg-dark-900 hover:text-foreground'
                  }`}
                >
                  <span>{item.icon}</span>
                  {item.name}
                </Link>
              ))}
            </nav>
          </aside>
        </div>
      )}

      {/* Main Content */}
      <main className="flex-1 flex flex-col min-w-0 overflow-hidden">
        {/* Top bar */}
        <header className="h-16 flex items-center justify-between px-4 md:px-6 bg-dark-800 border-b border-slate-700">
          <div className="flex items-center gap-3 md:hidden">
            <button
              onClick={() => setIsSidebarOpen(true)}
              aria-label="Toggle Menu"
              className="p-2 rounded-md bg-dark-900 border border-slate-700 text-slate-300 hover:text-white"
            >
              ☰
            </button>
            <span className="font-bold">🛡️ SecureVault</span>
          </div>
          
          <div className="flex items-center gap-4 ml-auto">
            <span className="text-sm text-slate-400">
              Welcome, <strong className="text-foreground">{user?.username}</strong>
            </span>
            <button 
              onClick={logout}
              className="px-3 py-1.5 text-sm rounded-md bg-dark-900 border border-slate-700 hover:bg-red-500/10 hover:text-red-400 hover:border-red-500/30 transition-colors"
            >
              Logout
            </button>
          </div>
        </header>

        {/* Page content */}
        <div className="flex-1 overflow-auto p-6">
          <div className="max-w-6xl mx-auto">
            {children}
          </div>
        </div>
      </main>
    </div>
  );
}

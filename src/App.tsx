import React, { useEffect, useState } from 'react';
import {
  api,
  loadStoredSession,
  registerUnauthorizedHandler,
  saveStoredSession,
} from './api/client';
import { CompareWorkspace } from './components/CompareWorkspace';
import {
  AuditLogsModal,
  DirectoryFooter,
  OpticalDepthBackdrop,
  TopNav,
} from './components/DesignPrimitives';
import { LoginPage } from './components/LoginPage';
import {
  BatchJobsPanel,
  MethodologyGuide,
  RoadmapPanel,
  VerificationRecordsPanel,
  WorkbenchSettingsPanel,
} from './components/SecondaryPages';
import type { UserSession } from './types';

function readPathname(): string {
  return window.location.pathname || '/';
}

export function App() {
  const [session, setSession] = useState<UserSession | null>(() => loadStoredSession());
  const [path, setPath] = useState<string>(() => readPathname());
  const [auditOpen, setAuditOpen] = useState(false);

  const navigate = (nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, '', nextPath);
    }
    setPath(nextPath);
    window.scrollTo({ top: 0, behavior: 'auto' });
  };

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      setSession(null);
      navigate('/login');
    });
  }, []);

  useEffect(() => {
    const onPopState = () => {
      setPath(readPathname());
      window.scrollTo({ top: 0, behavior: 'auto' });
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  // Validate stored session on mount
  useEffect(() => {
    if (!session) {
      if (path !== '/login') {
        navigate('/login');
      }
      return;
    }
    api.currentSession().catch(() => {
      // Server may have restarted with fresh in-memory sessions; re-issue quietly or redirect to /login
      saveStoredSession(null);
      setSession(null);
      navigate('/login');
    });
  }, []);

  const handleLoginSuccess = (nextSession: UserSession) => {
    saveStoredSession(nextSession);
    setSession(nextSession);
    navigate('/');
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    saveStoredSession(null);
    setSession(null);
    navigate('/login');
  };

  if (!session || path === '/login') {
    return <LoginPage onSuccess={handleLoginSuccess} />;
  }

  return (
    <div className="min-h-screen flex flex-col">
      <OpticalDepthBackdrop />
      <TopNav
        currentPath={path}
        session={session}
        onNavigate={navigate}
        onLogout={handleLogout}
      />

      <main className="flex-1 w-full max-w-[1280px] mx-auto px-4 sm:px-8 lg:px-10 pt-32 lg:pt-24 pb-24">
        {path === '/batch-jobs' ? (
          <BatchJobsPanel onNavigate={navigate} />
        ) : path === '/verification-records' ? (
          <VerificationRecordsPanel
            initialTab="ledger"
            onNavigate={navigate}
            onOpenAudit={() => setAuditOpen(true)}
          />
        ) : path === '/analytics' ? (
          <VerificationRecordsPanel
            initialTab="ledger"
            expandAnalyticsDefault
            onNavigate={navigate}
            onOpenAudit={() => setAuditOpen(true)}
          />
        ) : path === '/contracts' ? (
          <VerificationRecordsPanel
            initialTab="archive"
            onNavigate={navigate}
            onOpenAudit={() => setAuditOpen(true)}
          />
        ) : path === '/settings' ? (
          <WorkbenchSettingsPanel onOpenAudit={() => setAuditOpen(true)} />
        ) : path === '/roadmap' ? (
          <RoadmapPanel />
        ) : path === '/guides' ? (
          <MethodologyGuide onNavigate={navigate} />
        ) : (
          <CompareWorkspace
            onNavigate={navigate}
            onOpenAudit={() => setAuditOpen(true)}
          />
        )}
      </main>

      <DirectoryFooter onNavigate={navigate} />
      <AuditLogsModal open={auditOpen} onClose={() => setAuditOpen(false)} />
    </div>
  );
}

export default App;

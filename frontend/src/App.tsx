import { useState } from 'react';
import { AuthPage } from './auth/AuthPage';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import { DashboardPage } from './dashboard/DashboardPage';
import { ImportDialog } from './import/ImportDialog';
import './styles/app.css';

function Application() {
  const { user, loading, logout } = useAuth();
  const [importOpen, setImportOpen] = useState(false);
  const [calendarRevision, setCalendarRevision] = useState(0);
  if (loading) return <div className="loading-screen" role="status">로그인 상태 확인 중</div>;
  if (!user) return <AuthPage />;
  return <>
    <div className="session-bar"><span>{user.email}</span><button type="button" onClick={() => void logout()}>로그아웃</button></div>
    <DashboardPage revision={calendarRevision} onOpenImport={() => setImportOpen(true)} />
    <ImportDialog open={importOpen} onClose={() => setImportOpen(false)}
      onImported={() => setCalendarRevision((current) => current + 1)} />
  </>;
}

function App() { return <AuthProvider><Application /></AuthProvider>; }

export default App;

import { AuthPage } from './auth/AuthPage';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import { AppShell } from './shell/AppShell';
import './styles/app.css';
import './styles/ui-refresh.css';
import './notices/workspace-refresh.css';
import './scheduler/scheduler-refresh.css';
import './dashboard/calendar-refresh.css';

function Application() {
  const { user, loading, logout } = useAuth();
  if (loading) return <div className="loading-screen" role="status">로그인 상태 확인 중</div>;
  if (!user) return <AuthPage />;
  return <AppShell userEmail={user.email} onLogout={logout} />;
}

function App() { return <AuthProvider><Application /></AuthProvider>; }

export default App;

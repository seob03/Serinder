import { AuthPage } from './auth/AuthPage';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import { DashboardPage } from './dashboard/DashboardPage';
import './styles/app.css';

function Application() {
  const { user, loading, logout } = useAuth();
  if (loading) return <div className="loading-screen" role="status">로그인 상태 확인 중</div>;
  if (!user) return <AuthPage />;
  return <DashboardPage userEmail={user.email} onLogout={logout} />;
}

function App() { return <AuthProvider><Application /></AuthProvider>; }

export default App;

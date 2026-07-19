import { AuthPage } from './auth/AuthPage';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import { DashboardPage } from './dashboard/DashboardPage';
import './styles/app.css';

function Application() {
  const { user, loading, logout } = useAuth();
  if (loading) return <div className="loading-screen" role="status">로그인 상태 확인 중</div>;
  if (!user) return <AuthPage />;
  return <>
    <div className="session-bar"><span>{user.email}</span><button type="button" onClick={() => void logout()}>로그아웃</button></div>
    <DashboardPage />
  </>;
}

function App() { return <AuthProvider><Application /></AuthProvider>; }

export default App;

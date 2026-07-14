import { AuthPage } from './auth/AuthPage';
import { AuthProvider, useAuth } from './auth/AuthProvider';
import './styles/app.css';

function Application() {
  const { user, loading, logout } = useAuth();
  if (loading) return <div className="loading-screen" role="status">로그인 상태 확인 중</div>;
  if (!user) return <AuthPage />;
  return <main className="app-shell">
    <header className="app-header">
      <div><h1>세린더</h1><h2>내 일정</h2></div>
      <div className="account-actions"><span>{user.email}</span><button type="button" onClick={() => void logout()}>로그아웃</button></div>
    </header>
    <section className="panel" aria-label="일정 영역">가져온 일정과 개인 할 일이 여기에 표시됩니다.</section>
  </main>;
}

function App() { return <AuthProvider><Application /></AuthProvider>; }

export default App;

import { useRef, useState, type FormEvent } from 'react';
import { ApiRequestError } from '../api/client';
import { useAuth } from './AuthProvider';

type Mode = 'login' | 'signup';

export function AuthPage() {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<Mode>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const emailRef = useRef<HTMLInputElement>(null);
  const confirmationRef = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError('');
    if (mode === 'signup' && password !== confirmation) {
      setError('비밀번호가 일치하지 않습니다.');
      queueMicrotask(() => confirmationRef.current?.focus());
      return;
    }
    setPending(true);
    try {
      if (mode === 'login') await login(email, password);
      else await signup(email, password);
    } catch (cause) {
      const code = cause instanceof ApiRequestError ? cause.error.code : 'REQUEST_FAILED';
      setError(messageFor(code));
      queueMicrotask(() => emailRef.current?.focus());
    } finally {
      setPending(false);
    }
  }

  function switchMode() {
    setMode((current) => current === 'login' ? 'signup' : 'login');
    setError('');
    setConfirmation('');
  }

  return <main className="auth-layout">
    <section className="brand-panel" aria-labelledby="brand-title">
      <p className="eyebrow">SEJONG CALENDAR</p>
      <h1 id="brand-title">세린더</h1>
      <p>수업 일정과 개인 할 일을 한눈에 정리하세요.</p>
    </section>
    <section className="auth-card" aria-labelledby="auth-title">
      <h2 id="auth-title">{mode === 'login' ? '다시 만나 반가워요' : '세린더 시작하기'}</h2>
      <form onSubmit={submit} noValidate>
        <label htmlFor="auth-email">이메일</label>
        <input ref={emailRef} id="auth-email" type="email" required autoComplete="email"
          value={email} onChange={(event) => setEmail(event.target.value)} />
        <label htmlFor="auth-password">비밀번호</label>
        <input id="auth-password" type="password" required minLength={12}
          autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
          value={password} onChange={(event) => setPassword(event.target.value)} />
        {mode === 'signup' && <>
          <label htmlFor="auth-confirmation">비밀번호 확인</label>
          <input ref={confirmationRef} id="auth-confirmation" type="password" required minLength={12}
            autoComplete="new-password" value={confirmation}
            onChange={(event) => setConfirmation(event.target.value)} />
        </>}
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="primary-button" type="submit" disabled={pending}>
          {pending ? '처리 중…' : mode === 'login' ? '로그인' : '회원가입'}
        </button>
      </form>
      <button className="text-button" type="button" onClick={switchMode} disabled={pending}>
        {mode === 'login' ? '회원가입으로 전환' : '로그인으로 전환'}
      </button>
    </section>
  </main>;
}

function messageFor(code: string) {
  if (code === 'INVALID_CREDENTIALS') return '이메일 또는 비밀번호가 올바르지 않습니다.';
  if (code === 'EMAIL_ALREADY_EXISTS') return '이미 가입된 이메일입니다.';
  return '요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.';
}

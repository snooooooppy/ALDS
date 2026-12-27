import { useEffect, useState, type FormEvent } from 'react';
import { PortalPage } from './PortalPage';

const unavailable = '暂时无法连接账号服务，请重试。';
const endpoint = '/clinical/api/v1/session';
const channel =
  typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('alds-clinical-session');
if (channel) channel.onmessage = () => window.location.reload();

type Session = { name: string; token: string; maintain: boolean };

function refresh() {
  channel?.postMessage('changed');
  window.location.replace('/');
}

export function PortalSession() {
  const [session, setSession] = useState<Session | null>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [username, setUsername] = useState('');
  const [notice, setNotice] = useState('');
  const registering = mode === 'register';
  const secure = location.protocol === 'https:';
  useEffect(() => {
    let active: AbortController | undefined;
    async function check(controller: AbortController) {
      const timer = window.setTimeout(() => controller.abort(), 15000);
      const response = await fetch(endpoint, {
        cache: 'no-store',
        signal: controller.signal,
      }).finally(() => window.clearTimeout(timer));
      if (controller !== active) return;
      if (!response.ok && response.status !== 401) throw new Error();
      setError((previous) => (previous === unavailable ? '' : previous));
      if (response.status === 401) return setSession(null);
      const { token } = await response.json();
      const name = decodeURIComponent(response.headers.get('X-ALDS-Username') || '');
      if (controller === active) {
        const saved = sessionStorage.getItem('alds:resume');
        if (saved) {
          sessionStorage.removeItem('alds:resume');
          const { id, url } = JSON.parse(saved);
          if (
            id === response.headers.get('X-ALDS-User-ID') &&
            typeof url === 'string' &&
            url.startsWith('/clinical/')
          ) {
            window.location.replace(url);
            return;
          }
        }
        setSession({ token, name, maintain: response.headers.get('X-ALDS-Maintain') !== '0' });
      }
    }
    const verify = () => {
      active?.abort();
      const controller = new AbortController();
      active = controller;
      void check(controller).catch(() => {
        if (controller === active) {
          setSession(null);
          setError(unavailable);
        }
      });
    };
    verify();
    const resume = (event: PageTransitionEvent) => {
      if (event.persisted) verify();
    };
    window.addEventListener('pageshow', resume);
    window.addEventListener('focus', verify);
    return () => {
      active?.abort();
      active = undefined;
      window.removeEventListener('pageshow', resume);
      window.removeEventListener('focus', verify);
    };
  }, []);

  async function submit(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    const data = event && new FormData(event.currentTarget);
    if (data && mode !== 'login' && data.get('password') !== data.get('confirm')) {
      setError('两次输入的密码不一致');
      return;
    }
    setBusy(true);
    setNotice('');
    setError('');
    try {
      const response = await fetch(
        endpoint + (!data ? '/logout' : registering ? '/register' : '/login'),
        {
          method: 'POST',
          signal: AbortSignal.timeout(15000),
          headers: data
            ? { 'Content-Type': 'application/json' }
            : { 'X-ALDS-Token': session?.token ?? '' },
          body: data
            ? JSON.stringify({
                username: data.get('username'),
                password: data.get('password'),
                ...(!registering && { remember: secure && data.has('remember') }),
              })
            : undefined,
        },
      );
      if (response.ok && registering && data) {
        setMode('login');
        setNotice('注册成功，请使用新账号登录。');
        return;
      }
      if (response.ok || (!data && response.status === 401)) return refresh();
      const problem = await response.json().catch(() => null);
      setError(
        response.status === 429
          ? '尝试次数过多，请稍后再试'
          : problem?.message || '操作失败，请刷新后重试',
      );
    } catch {
      setError('连接超时，请重试。');
    } finally {
      setBusy(false);
    }
  }

  if (session === undefined) return <main className="session-screen">正在连接智能物流门户…</main>;
  if (session)
    return (
      <PortalPage
        maintain={session.maintain}
        account={
          session.name && (
            <button
              type="button"
              className="session-exit"
              disabled={busy}
              onClick={() => void submit()}
            >
              {session.name} · 退出登录
            </button>
          )
        }
        error={error}
      />
    );
  return (
    <main className="session-screen">
      <form onSubmit={submit}>
        <strong>ALDS</strong>
        <h1>{registering ? '注册业务账号' : '登录智能物流门户'}</h1>
        <p>
          {registering
            ? '注册后即可使用临床物流和商业化物流。'
            : '使用同一账号访问临床物流和商业化物流。'}
        </p>
        {notice && <p role="status">{notice}</p>}
        <label htmlFor="username">用户名</label>
        <input
          id="username"
          name="username"
          required
          maxLength={64}
          autoComplete="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          readOnly={busy}
        />
        <label htmlFor="password">密码</label>
        <input
          key={mode}
          id="password"
          name="password"
          type="password"
          required
          minLength={registering ? 12 : 1}
          maxLength={256}
          autoComplete={registering ? 'new-password' : 'current-password'}
        />
        {registering && (
          <>
            <small>密码长度为 12 至 256 个字符。</small>
            <label htmlFor="confirm">确认密码</label>
            <input
              id="confirm"
              name="confirm"
              type="password"
              autoComplete="new-password"
              required
              maxLength={256}
            />
          </>
        )}
        {secure && !registering && (
          <label>
            <input type="checkbox" name="remember" /> 在个人设备上保持登录 7 天
          </label>
        )}
        {!secure && <p>内网 HTTP 测试 · 仅使用专用测试口令和模拟数据。</p>}
        {error && <div role="alert">{error}</div>}
        <button type="submit" disabled={busy}>
          {busy ? '处理中…' : registering ? '确认注册' : '登录'}
        </button>
        <button
          className="session-switch"
          type="button"
          disabled={busy}
          onClick={(event) => {
            event.currentTarget.form?.reset();
            setMode(mode === 'login' ? 'register' : 'login');
            setError('');
            setNotice('');
          }}
        >
          {mode === 'login' ? '注册账号' : '返回登录'}
        </button>
      </form>
    </main>
  );
}

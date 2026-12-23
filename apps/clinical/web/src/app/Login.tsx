import { Alert, Button, Card, Checkbox, Form, Input } from 'antd';
import { useState } from 'react';
import { API_PREFIX, sessionChanged } from '@/services/httpClient';

export function Login() {
  const secure = window.location.protocol === 'https:';
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(values: { username: string; password: string; remember?: boolean }) {
    setBusy(true);
    try {
      const response = await fetch(API_PREFIX + '/session/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(values),
        signal: AbortSignal.timeout(15000),
      });
      if (response.ok) {
        sessionChanged();
        return;
      }
      setError(response.status === 401 ? '账号或口令不正确' : '暂时无法登录，请稍后重试');
    } catch {
      setError('连接失败，请检查网络后重试');
    } finally {
      setBusy(false);
    }
  }
  return (
    <main
      style={{ minHeight: '100dvh', display: 'grid', placeItems: 'center', background: '#f2f5f9' }}
    >
      <Card style={{ width: 'min(380px,92vw)' }} title="ALDS 临床工作台">
        <Form layout="vertical" onFinish={submit}>
          <Form.Item
            label="账号"
            name="username"
            rules={[{ required: true, message: '请输入账号' }]}
          >
            <Input autoComplete="username" maxLength={64} />
          </Form.Item>
          <Form.Item
            label="口令"
            name="password"
            rules={[{ required: true, message: '请输入口令' }]}
          >
            <Input.Password autoComplete="current-password" maxLength={256} />
          </Form.Item>
          {secure ? (
            <Form.Item name="remember" valuePropName="checked">
              <Checkbox>在个人设备上保持登录 7 天</Checkbox>
            </Form.Item>
          ) : (
            <Alert
              type="warning"
              showIcon
              title="内网 HTTP 测试 · 1 小时后重新登录"
              description="连接未加密。仅用专用测试口令和模拟数据，请勿使用公司密码。"
            />
          )}
          {error && <Alert type="error" role="alert" title={error} />}
          <Button type="primary" block loading={busy} htmlType="submit">
            登录
          </Button>
          <Button type="link" block href="/">
            前往门户注册账号
          </Button>
        </Form>
      </Card>
    </main>
  );
}

import { Button, Modal } from 'antd';
import { useEffect, useLayoutEffect, useRef } from 'react';
import { useBlocker } from 'react-router-dom';

type Action = () => boolean | void | Promise<boolean | void>;
let guard: { save: Action; discard: Action; busy: boolean } | undefined;
let prompting: Promise<boolean> | undefined;

export async function allowLeave() {
  if (!guard) return true;
  if (guard.busy) return false;
  if (prompting) return prompting;
  const { save, discard } = guard;
  prompting = new Promise<boolean>((resolve) => {
    let submitting = false;
    const choose = async (action: Action) => {
      if (submitting) return;
      submitting = true;
      modal.update({ keyboard: false, footer: null, content: '正在处理修改…' });
      try {
        resolve((await action()) !== false);
      } catch {
        resolve(false);
      } finally {
        modal.destroy();
      }
    };
    const modal = Modal.confirm({
      title: '有未保存的修改',
      content: '离开不会放弃任务。请选择如何处理本次修改。',
      centered: true,
      onCancel: () => resolve(false),
      footer: () => (
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <Button
            onClick={() => {
              modal.destroy();
              resolve(false);
            }}
          >
            继续编辑
          </Button>
          <Button danger onClick={() => void choose(discard)}>
            放弃修改
          </Button>
          <Button type="primary" onClick={() => void choose(save)}>
            保存并离开
          </Button>
        </div>
      ),
    });
  });
  try {
    return await prompting;
  } finally {
    prompting = undefined;
  }
}

export function useLeaveGuard(dirty: boolean, save: Action, discard: Action, busy = false) {
  useLayoutEffect(() => {
    if (!dirty && !busy) return;
    const current = { save, discard, busy };
    guard = current;
    return () => {
      if (guard === current) guard = undefined;
    };
  }, [dirty, save, discard, busy]);
  useEffect(() => {
    function saveShortcut(e: KeyboardEvent) {
      if (
        !(e.ctrlKey || e.metaKey) ||
        e.key.toLowerCase() !== 's' ||
        e.isComposing ||
        e.defaultPrevented
      )
        return;
      e.preventDefault();
      if (guard && !guard.busy && !prompting) void guard.save();
    }
    function warn(e: BeforeUnloadEvent) {
      if (!guard) return;
      e.preventDefault();
      e.returnValue = true;
    }
    window.addEventListener('keydown', saveShortcut);
    window.addEventListener('beforeunload', warn);
    return () => {
      window.removeEventListener('keydown', saveShortcut);
      window.removeEventListener('beforeunload', warn);
    };
  }, []);
}

// Register once in the data router. Hash changes switch master tabs without leaving the editor.
export function useNavigationGuard() {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      !!guard &&
      (currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search),
  );
  const handling = useRef(false);
  useEffect(() => {
    if (blocker.state !== 'blocked' || handling.current) return;
    handling.current = true;
    void allowLeave().then((ok) => {
      handling.current = false;
      if (ok) blocker.proceed();
      else blocker.reset();
    });
  }, [blocker]);
  useEffect(() => {
    function portal(e: MouseEvent) {
      if (!guard || e.defaultPrevented || e.ctrlKey || e.metaKey || !(e.target instanceof Element))
        return;
      const link = e.target.closest<HTMLAnchorElement>('a.hub-return');
      if (!link) return;
      e.preventDefault();
      void allowLeave().then((ok) => {
        if (ok) {
          guard = undefined;
          window.location.assign(link.href);
        }
      });
    }
    document.addEventListener('click', portal);
    return () => document.removeEventListener('click', portal);
  }, []);
}

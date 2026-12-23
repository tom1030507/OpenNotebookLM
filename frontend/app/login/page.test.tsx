// @vitest-environment jsdom

import React from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { renderToString } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import LoginPage from './page';
import api, { ApiError } from '@/lib/api';
import { AUTH_TOKEN_COOKIE, isOfflineDemoSession } from '@/lib/session';
import useStore from '@/store/useStore';

const push = vi.fn();
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
}));


const cookieValue = (name: string) => document.cookie
  .split('; ')
  .find((entry) => entry.startsWith(`${name}=`))
  ?.slice(name.length + 1);


const fillIn = (label: RegExp | string, value: string) => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};


// In either mode one button submits and the other toggles, so the submit
// button is the one whose name matches the mode.
const submit = (name: 'Login' | 'Register' = 'Login') => fireEvent.click(
  screen.getByRole('button', { name }),
);

const switchToRegister = () => fireEvent.click(
  screen.getByRole('button', { name: 'Register' }),
);


beforeEach(() => {
  push.mockClear();
  window.localStorage.clear();
  document.cookie = `${AUTH_TOKEN_COOKIE}=; Path=/; Max-Age=0`;
  useStore.getState().resetForTests();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});


describe('login page before the browser has loaded its scripts', () => {
  it('cannot be submitted, so the password never ends up in the address', () => {
    const container = document.createElement('div');
    container.innerHTML = renderToString(<LoginPage />);

    // A press on the mode switch would be lost, so it waits as well.
    expect(Array.from(container.querySelectorAll('button')).find(
      (button) => button.textContent === 'Register',
    )).toHaveProperty('disabled', true);
    // With its default button disabled a form ignores Enter as well. Submitted
    // without scripts it would load /login?username=...&password=...
    expect(container.querySelector('button[type="submit"]')).toHaveProperty('disabled', true);
  });

  it('keeps what was typed in the meantime', async () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue({ username: 'demo', password: 'demo1234' });
    const login = vi.spyOn(api, 'login').mockRejectedValue(new ApiError(401, 'Nope'));
    const container = document.createElement('div');
    document.body.appendChild(container);
    container.innerHTML = renderToString(<LoginPage />);
    container.querySelector<HTMLInputElement>('#username')!.value = 'ada';
    container.querySelector<HTMLInputElement>('#password')!.value = 'typed-early';

    render(<LoginPage />, { container, hydrate: true });
    await screen.findByRole('button', { name: 'Use demo account' });
    submit();

    await waitFor(() => expect(login).toHaveBeenCalledWith({
      username: 'ada',
      password: 'typed-early',
    }));
    container.remove();
  });
});


describe('login page', () => {
  it('shows demo credentials without a separate offline entry button', () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue(null);
    render(<LoginPage />);
    expect(screen.queryByRole('button', { name: 'Try offline demo' })).toBeNull();
    expect(screen.getByText(/demo \/ demo1234/)).toBeTruthy();
  });

  it.each([
    new TypeError('Failed to fetch'),
    new ApiError(500, 'Proxy unavailable'),
    new ApiError(502, 'Bad Gateway'),
    new DOMException('Timed out', 'AbortError'),
  ])(
    'opens the offline demo for demo credentials when the backend is unavailable: %s', async (error) => {
      vi.spyOn(api, 'getDemoAccount').mockResolvedValue(null);
      vi.spyOn(api, 'login').mockRejectedValue(error);
      render(<LoginPage />);
      fillIn('Username', 'demo');
      fillIn('Password', 'demo1234');
      submit();
      await waitFor(() => expect(push).toHaveBeenCalledWith('/'));
      expect(isOfflineDemoSession()).toBe(true);
    },
  );

  it('does not turn a backend password rejection into an offline session', async () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue(null);
    vi.spyOn(api, 'login').mockRejectedValue(new ApiError(401, 'Incorrect password'));
    render(<LoginPage />);
    fillIn('Username', 'demo');
    fillIn('Password', 'demo1234');
    submit();
    expect(await screen.findByText('Incorrect password')).toBeTruthy();
    expect(push).not.toHaveBeenCalled();
    expect(isOfflineDemoSession()).toBe(false);
  });

  it('keeps non-demo accounts on the login page when the backend is unavailable', async () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue(null);
    vi.spyOn(api, 'login').mockRejectedValue(new TypeError('Failed to fetch'));
    render(<LoginPage />);
    fillIn('Username', 'reader');
    fillIn('Password', 'demo1234');
    submit();
    expect(await screen.findByText('Failed to fetch')).toBeTruthy();
    expect(push).not.toHaveBeenCalled();
    expect(isOfflineDemoSession()).toBe(false);
  });

  it('signs in through the shared API client and opens the workspace', async () => {
    const login = vi.spyOn(api, 'login').mockResolvedValue({
      access_token: 'a-signed-token',
      token_type: 'bearer',
    });
    vi.spyOn(api, 'getAccount').mockResolvedValue({
      id: 'user-1',
      username: 'ada',
      email: 'ada@example.com',
      created_at: '2026-01-01T00:00:00Z',
    });

    render(<LoginPage />);
    fillIn(/username/i, 'ada');
    fillIn(/^password$/i, 'lovelace-1843');
    submit();

    await waitFor(() => expect(push).toHaveBeenCalledWith('/'));
    expect(login).toHaveBeenCalledWith({
      username: 'ada',
      password: 'lovelace-1843',
    });
    expect(window.localStorage.getItem('auth_token')).toBe('a-signed-token');
    expect(cookieValue(AUTH_TOKEN_COOKIE)).toBe('a-signed-token');
    expect(JSON.parse(window.localStorage.getItem('user') as string)).toEqual({
      username: 'ada',
      email: 'ada@example.com',
    });
  });

  it('clears account A workspace state before storing account B', async () => {
    window.localStorage.setItem('user', JSON.stringify({
      username: 'account-a',
      email: 'a@example.com',
    }));
    useStore.setState({
      projects: [{
        id: 'project-a',
        name: 'Account A project',
        description: null,
        meta_json: {},
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        document_count: 1,
        conversation_count: 1,
        role: 'owner',
      }],
      currentProject: {
        id: 'project-a',
        name: 'Account A project',
        description: null,
        meta_json: {},
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        document_count: 1,
        conversation_count: 1,
        role: 'owner',
      },
      documents: [{
        id: 'document-a',
        name: 'Account A document',
        type: 'text',
        isOwnedByCaller: true,
        meta: {},
        status: 'ready',
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        chunk_count: 1,
      }],
      conversations: [{
        id: 'conversation-a',
        project_id: 'project-a',
        title: 'Account A conversation',
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        message_count: 1,
      }],
      currentConversation: {
        id: 'conversation-a',
        project_id: 'project-a',
        title: 'Account A conversation',
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        message_count: 1,
      },
      messages: [{
        id: 'message-a',
        conversation_id: 'conversation-a',
        role: 'user',
        content: 'Account A message',
        citations: [],
        created_at: '2026-08-23T00:00:00Z',
      }],
      sidebarOpen: false,
      studioOpen: false,
      notifyOnProcessingComplete: false,
    });
    vi.spyOn(api, 'login').mockResolvedValue({
      access_token: 'account-b-token',
      token_type: 'bearer',
    });
    vi.spyOn(api, 'getAccount').mockResolvedValue({
      id: 'user-b',
      username: 'account-b',
      email: 'b@example.com',
      created_at: '2026-08-23T00:00:00Z',
    });

    render(<LoginPage />);
    fillIn(/username/i, 'account-b');
    fillIn(/^password$/i, 'account-b-password');
    submit();

    await waitFor(() => expect(push).toHaveBeenCalledWith('/'));
    expect(useStore.getState()).toMatchObject({
      projects: [],
      currentProject: null,
      documents: [],
      conversations: [],
      currentConversation: null,
      messages: [],
      sidebarOpen: false,
      studioOpen: false,
      notifyOnProcessingComplete: false,
    });
  });

  it('clears stale workspace state when the first project fetch fails', async () => {
    useStore.setState({
      projects: [{
        id: 'project-a',
        name: 'Account A project',
        description: null,
        meta_json: {},
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        document_count: 1,
        conversation_count: 1,
        role: 'owner',
      }],
      currentProject: {
        id: 'project-a',
        name: 'Account A project',
        description: null,
        meta_json: {},
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        document_count: 1,
        conversation_count: 1,
        role: 'owner',
      },
      documents: [{
        id: 'document-a',
        name: 'Account A document',
        type: 'text',
        isOwnedByCaller: true,
        meta: {},
        status: 'ready',
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        chunk_count: 1,
      }],
      conversations: [{
        id: 'conversation-a',
        project_id: 'project-a',
        title: 'Account A conversation',
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        message_count: 1,
      }],
      currentConversation: {
        id: 'conversation-a',
        project_id: 'project-a',
        title: 'Account A conversation',
        created_at: '2026-08-23T00:00:00Z',
        updated_at: '2026-08-23T00:00:00Z',
        message_count: 1,
      },
      messages: [{
        id: 'message-a',
        conversation_id: 'conversation-a',
        role: 'user',
        content: 'Account A message',
        citations: [],
        created_at: '2026-08-23T00:00:00Z',
      }],
      sidebarOpen: false,
      studioOpen: false,
      notifyOnProcessingComplete: false,
    });
    vi.spyOn(api, 'getProjects').mockRejectedValue(new Error('Network unavailable'));
    vi.spyOn(console, 'error').mockImplementation(() => undefined);

    await act(async () => {
      await useStore.getState().fetchProjects();
    });

    expect(useStore.getState()).toMatchObject({
      projects: [],
      currentProject: null,
      documents: [],
      conversations: [],
      currentConversation: null,
      messages: [],
      sidebarOpen: false,
      studioOpen: false,
      notifyOnProcessingComplete: false,
    });
  });

  it('shows a wrong password as an error in the form and stays put', async () => {
    vi.spyOn(api, 'login').mockRejectedValue(
      new Error('Incorrect username or password'),
    );

    render(<LoginPage />);
    fillIn(/username/i, 'ada');
    fillIn(/^password$/i, 'not-my-password');
    submit();

    expect(await screen.findByText('Incorrect username or password')).toBeTruthy();
    expect(push).not.toHaveBeenCalled();
    expect(window.localStorage.getItem('auth_token')).toBeNull();
    expect(cookieValue(AUTH_TOKEN_COOKIE)).toBeUndefined();
    expect(screen.getByRole('button', { name: 'Login' })).toBeTruthy();
  });

  it('registers and then signs the new account in', async () => {
    const register = vi.spyOn(api, 'register').mockResolvedValue({
      id: 'user-1',
      username: 'grace',
      email: 'grace@example.com',
      created_at: '2026-01-01T00:00:00Z',
    });
    vi.spyOn(api, 'login').mockResolvedValue({
      access_token: 'a-new-token',
      token_type: 'bearer',
    });

    render(<LoginPage />);
    switchToRegister();
    fillIn(/username/i, 'grace');
    fillIn(/email/i, 'grace@example.com');
    fillIn(/^password$/i, 'hopper-secret');
    fillIn(/confirm password/i, 'hopper-secret');
    submit('Register');

    await waitFor(() => expect(push).toHaveBeenCalledWith('/'));
    expect(register).toHaveBeenCalledWith({
      username: 'grace',
      email: 'grace@example.com',
      password: 'hopper-secret',
    });
    expect(cookieValue(AUTH_TOKEN_COOKIE)).toBe('a-new-token');
  });

  it('reports a rejected registration without leaving a session behind', async () => {
    vi.spyOn(api, 'register').mockRejectedValue(
      new Error('That username or email is already registered'),
    );
    const login = vi.spyOn(api, 'login');

    render(<LoginPage />);
    switchToRegister();
    fillIn(/username/i, 'grace');
    fillIn(/email/i, 'grace@example.com');
    fillIn(/^password$/i, 'hopper-secret');
    fillIn(/confirm password/i, 'hopper-secret');
    submit('Register');

    expect(
      await screen.findByText('That username or email is already registered'),
    ).toBeTruthy();
    expect(login).not.toHaveBeenCalled();
    expect(cookieValue(AUTH_TOKEN_COOKIE)).toBeUndefined();
  });

  it('states the username and password rules on the register form only (#230)', () => {
    render(<LoginPage />);
    const username = screen.getByLabelText(/username/i) as HTMLInputElement;
    expect(username.minLength).toBe(-1);
    expect(screen.queryByText('At least 8 characters.')).toBeNull();

    switchToRegister();

    expect((screen.getByLabelText(/username/i) as HTMLInputElement).minLength).toBe(3);
    expect((screen.getByLabelText(/^password$/i) as HTMLInputElement).minLength).toBe(8);
    expect(screen.getByText('3 to 64 characters.')).toBeTruthy();
    expect(screen.getByText('At least 8 characters.')).toBeTruthy();
  });

  it('catches mismatched passwords before calling the API', async () => {
    const register = vi.spyOn(api, 'register');

    render(<LoginPage />);
    switchToRegister();
    fillIn(/username/i, 'grace');
    fillIn(/email/i, 'grace@example.com');
    fillIn(/^password$/i, 'hopper-secret');
    fillIn(/confirm password/i, 'hopper-secrets');
    submit('Register');

    expect(await screen.findByText('Passwords do not match')).toBeTruthy();
    expect(register).not.toHaveBeenCalled();
  });

  it('does not restore the old admin shortcut', () => {
    // Offline preview must not revive the old admin/admin123 authentication bypass.
    render(<LoginPage />);

    expect(screen.queryByRole('button', { name: /Quick Demo Access/ })).toBeNull();
    expect(screen.queryByText(/admin123/)).toBeNull();
  });

  it('sends the old demo credentials to the backend like any others', async () => {
    const login = vi.spyOn(api, 'login').mockRejectedValue(
      new Error('Incorrect username or password'),
    );

    render(<LoginPage />);
    fillIn(/username/i, 'admin');
    fillIn(/^password$/i, 'admin123');
    submit();

    expect(await screen.findByText('Incorrect username or password')).toBeTruthy();
    expect(login).toHaveBeenCalledWith({
      username: 'admin',
      password: 'admin123',
    });
    expect(push).not.toHaveBeenCalled();
    expect(cookieValue(AUTH_TOKEN_COOKIE)).toBeUndefined();
  });
  it('offers the demo account the backend publishes', async () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue({
      username: 'demo',
      password: 'demo1234',
    });

    render(<LoginPage />);

    const hint = await screen.findByTestId('demo-account-hint');
    expect(hint.textContent).toContain('demo');
    expect(hint.textContent).toContain('demo1234');
  });

  it('signs in with the published demo account in one click (#235)', async () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue({
      username: 'demo',
      password: 'demo1234',
    });
    const login = vi.spyOn(api, 'login').mockResolvedValue({
      access_token: 'a-signed-token',
      token_type: 'bearer',
    });
    vi.spyOn(api, 'getAccount').mockResolvedValue({
      id: 'user-1',
      username: 'demo',
      email: 'demo@example.com',
      created_at: '2026-01-01T00:00:00Z',
    });

    render(<LoginPage />);
    fireEvent.click(await screen.findByRole('button', { name: /use demo account/i }));

    await waitFor(() => expect(login).toHaveBeenCalledWith({
      username: 'demo',
      password: 'demo1234',
    }));
    await waitFor(() => expect(push).toHaveBeenCalledWith('/'));
    expect((screen.getByLabelText(/username/i) as HTMLInputElement).value).toBe('demo');
  });

  it('shows no demo hint when the deployment publishes none', async () => {
    vi.spyOn(api, 'getDemoAccount').mockResolvedValue(null);

    render(<LoginPage />);

    await waitFor(() => expect(api.getDemoAccount).toHaveBeenCalled());
    expect(screen.queryByTestId('demo-account-hint')).toBeNull();
  });
});

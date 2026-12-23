// @vitest-environment jsdom

import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';

import Home from '@/app/page';
import {
  desktopWorkspaceReducer,
  getDesktopWorkspaceStyle,
  initialDesktopWorkspaceState,
  resolveDesktopWorkspaceMetrics,
} from '@/components/desktopLayout';
import type { Conversation, Document, Project } from '@/lib/api';
import useStore from '@/store/useStore';

// Home renders TopNav, which navigates on sign-out.
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: () => {} }),
}));


const originalStoreState = useStore.getState();
const project: Project = {
  id: 'project-1',
  name: 'Layout test project',
  description: null,
  meta_json: {},
  created_at: '2026-08-12T00:00:00Z',
  updated_at: '2026-08-12T00:00:00Z',
  document_count: 2,
  conversation_count: 1,
  role: 'owner',
};
const documents: Document[] = [
  {
    id: 'document-1',
    name: 'First document',
    type: 'text',
    isOwnedByCaller: true,
    content: 'First content',
    meta: {},
    status: 'ready',
    created_at: '2026-08-12T00:00:00Z',
    updated_at: '2026-08-12T00:00:00Z',
    chunk_count: 1,
  },
  {
    id: 'document-2',
    name: 'Second document',
    type: 'text',
    isOwnedByCaller: true,
    content: 'Second content',
    meta: {},
    status: 'ready',
    created_at: '2026-08-12T00:00:00Z',
    updated_at: '2026-08-12T00:00:00Z',
    chunk_count: 1,
  },
];
const conversation: Conversation = {
  id: 'conversation-1',
  project_id: project.id,
  title: 'Layout test conversation',
  created_at: '2026-08-12T00:00:00Z',
  updated_at: '2026-08-12T00:00:00Z',
  message_count: 0,
};

function configureWorkspaceStore() {
  useStore.setState({
    ...originalStoreState,
    projects: [project],
    currentProject: project,
    loadingProjects: false,
    documents,
    loadingDocuments: false,
    uploadProgress: {},
    conversations: [conversation],
    currentConversation: conversation,
    messages: [],
    loadingConversations: false,
    loadingMessages: false,
    fetchProjects: vi.fn(async () => undefined),
    selectProject: vi.fn(),
    createProject: vi.fn(async () => project),
    deleteProject: vi.fn(async () => undefined),
    fetchDocuments: vi.fn(async () => undefined),
    uploadDocument: vi.fn(async () => undefined),
    createDocument: vi.fn(async () => undefined),
    deleteDocument: vi.fn(async () => undefined),
    fetchConversations: vi.fn(async () => undefined),
    selectConversation: vi.fn(async () => undefined),
    createConversation: vi.fn(async () => conversation),
    updateConversation: vi.fn(async () => undefined),
    deleteConversation: vi.fn(async () => undefined),
    fetchMessages: vi.fn(async () => ({
      status: 'applied' as const,
      epoch: 0,
      generation: 0,
      projectId: project.id,
      conversationId: conversation.id,
    })),
    sendQuery: vi.fn(async () => undefined),
    toggleSidebar: vi.fn(),
    toggleStudio: vi.fn(),
  }, true);
}

beforeEach(() => {
  configureWorkspaceStore();
});

afterEach(() => {
  cleanup();
  useStore.getState().resetForTests();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** The value as a style reports it back: browsers write the zero in minmax(0, 1fr) as 0px. */
const asReported = (
  property: 'gridTemplateColumns' | 'gridTemplateRows',
  value: unknown,
): string => {
  const probe = document.createElement('div');
  probe.style[property] = String(value);
  // An unreadable value reads back empty, and would match a missing style.
  expect(probe.style[property]).not.toBe('');
  return probe.style[property];
};

describe('desktop workspace layout', () => {
  // From the `xl` breakpoint up, conversations live in the left column with
  // Sources, so the grid has three tracks and the answer gets the rest.
  test.each([
    [1280, 240, 820, 220],
    [1440, 259.2, 950.4, 230.4],
    [1920, 288, 1360, 272],
  ])(
    'keeps a dominant center between the sidebar and Studio at %ipx',
    (viewportWidth, sources, center, studio) => {
      const metrics = resolveDesktopWorkspaceMetrics(
        viewportWidth,
        initialDesktopWorkspaceState,
        false,
      );

      expect(metrics.sources).toBeCloseTo(sources);
      expect(metrics.center).toBeCloseTo(center);
      expect(metrics.conversations).toBe(0);
      expect(metrics.studio).toBeCloseTo(studio);
      expect(metrics.total).toBeCloseTo(viewportWidth);
      expect(metrics.center).toBeGreaterThanOrEqual(800);
      expect(metrics.center).toBeGreaterThan(metrics.sources + metrics.studio);
    },
  );

  test('renders center-relative welcome sizing through the production DOM contract', () => {
    const { container } = render(createElement(Home));
    const workspace = container.querySelector<HTMLElement>(
      '[data-layout="desktop-workspace"]',
    );
    const chat = container.querySelector<HTMLElement>(
      '[data-layout="chat-workspace"]',
    );
    const hero = container.querySelector<HTMLElement>(
      '[data-layout="welcome-hero"]',
    );
    const icon = container.querySelector<HTMLElement>(
      '[data-layout="welcome-icon"]',
    );
    const actions = container.querySelector<HTMLElement>(
      '[data-layout="welcome-actions"]',
    );
    // The fixture project already holds two ready documents, so the hero asks
    // for a question rather than for a source.
    const title = screen.getByRole('heading', {
      name: 'Ask anything about your sources',
    });

    expect(workspace?.style.gridTemplateColumns).toBe(asReported(
      'gridTemplateColumns',
      getDesktopWorkspaceStyle(initialDesktopWorkspaceState).gridTemplateColumns,
    ));
    expect(chat?.style.containerType).toBe('inline-size');
    expect(hero?.style.maxWidth).toBe('60rem');
    expect(icon?.style.width).toContain('cqw');
    expect(title.style.fontSize).toContain('cqw');
    expect(actions?.style.gap).toContain('cqw');
  });

  test('pins the desktop grid row to the available workspace height', () => {
    const { container } = render(createElement(Home));
    const workspace = container.querySelector<HTMLElement>(
      '[data-layout="desktop-workspace"]',
    );

    expect(workspace?.style.gridTemplateRows).toBe(
      asReported('gridTemplateRows', 'minmax(0, 1fr)'),
    );
  });

  test('keeps the start of an overflowing welcome screen reachable', () => {
    const { container } = render(createElement(Home));
    const hero = container.querySelector<HTMLElement>(
      '[data-layout="welcome-hero"]',
    );
    const frameClasses = hero?.parentElement?.className.split(/\s+/) ?? [];

    expect(frameClasses).toContain('min-h-full');
    expect(frameClasses).not.toContain('h-full');
  });

  test('uses a focused no-project layout and restores the full workspace on selection', () => {
    useStore.setState({ currentProject: null, currentConversation: null });
    const { container } = render(createElement(Home));
    const workspace = container.querySelector<HTMLElement>(
      '[data-layout="desktop-workspace"]',
    );
    const studio = screen.getByRole('complementary', { name: 'Studio' });
    const focusedState = {
      ...initialDesktopWorkspaceState,
      studio: true,
    };
    const noProjectColumns = getDesktopWorkspaceStyle(
      focusedState,
      false,
    ).gridTemplateColumns;

    expect(workspace?.style.gridTemplateColumns).toBe(
      asReported('gridTemplateColumns', noProjectColumns),
    );
    expect(noProjectColumns).toBe(
      'clamp(15rem, 18vw, 18rem) minmax(0, 1fr) 0 3rem',
    );
    expect(
      resolveDesktopWorkspaceMetrics(
        1024,
        focusedState,
        false,
      ).center,
    ).toBe(736);
    expect(studio.getAttribute('data-panel-state')).toBe('collapsed');
    expect(screen.queryByRole('heading', { name: 'Conversations' })).toBeNull();
    expect(screen.queryByText('Select or create a project to get started')).toBeNull();

    act(() => {
      useStore.setState({ currentProject: project });
    });

    expect(workspace?.style.gridTemplateColumns).toBe(asReported(
      'gridTemplateColumns',
      getDesktopWorkspaceStyle(initialDesktopWorkspaceState, true)
        .gridTemplateColumns,
    ));
    expect(studio.getAttribute('data-panel-state')).toBe('expanded');
    expect(screen.getByRole('heading', { name: 'Conversations' })).toBeTruthy();
  });

  test('renders the no-project desktop grid deterministically during SSR', () => {
    useStore.setState({ currentProject: null, currentConversation: null });

    const firstMarkup = renderToStaticMarkup(createElement(Home));
    const secondMarkup = renderToStaticMarkup(createElement(Home));

    expect(firstMarkup).toBe(secondMarkup);
    expect(firstMarkup).toContain(
      'grid-template-columns:clamp(15rem, 18vw, 18rem) minmax(0, 1fr) 0 3rem',
    );
  });

  test('opens the no-project Studio drawer with its full content visible', () => {
    useStore.setState({ currentProject: null, currentConversation: null });
    render(createElement(Home));

    fireEvent.click(screen.getByRole('button', { name: 'Open Studio panel' }));
    const drawer = screen.getByRole('dialog', { name: 'Studio panel' });
    const studio = within(drawer).getByRole('complementary', { name: 'Studio' });

    expect(studio.getAttribute('data-panel-state')).toBe('expanded');
    expect(within(drawer).queryByRole('button', { name: 'Expand Studio' })).toBeNull();
    expect(within(drawer).getByRole('button', { name: 'Audio summary' })).toBeTruthy();
  });

  test('opens Sources in full in a drawer without expanding the desktop sidebar', () => {
    useStore.setState({ documents: [], conversations: [], currentConversation: null });
    render(createElement(Home));
    fireEvent.click(screen.getByLabelText('Collapse Sources'));
    fireEvent.click(screen.getByLabelText('Open Sources panel'));
    const drawer = within(screen.getByRole('dialog', { name: 'Sources panel' }));

    expect(drawer.getByRole('button', { name: 'Add Source' })).toBeTruthy();
    expect(drawer.queryByLabelText(/^(Expand|Collapse) Sources$/)).toBeNull();
    fireEvent.click(drawer.getByLabelText('Close Sources panel'));
    expect(screen.getByLabelText('Expand Sources')).toBeTruthy();
  });

  test('clears the local source filter when switching projects', () => {
    render(createElement(Home));
    fireEvent.change(screen.getByLabelText('Search sources'), { target: { value: 'First' } });
    expect(screen.queryByText('Second document')).toBeNull();

    act(() => useStore.setState({
      currentProject: { ...project, id: 'project-2', name: 'Next project' },
      documents: [],
    }));
    act(() => useStore.setState({ documents: [documents[1]] }));

    expect(screen.getByLabelText<HTMLInputElement>('Search sources').value).toBe('');
    expect(screen.getByText('Second document')).toBeTruthy();
  });

  test('collapses and restores Sources through Home without losing local state or focus', () => {
    const { container } = render(createElement(Home));
    const workspace = container.querySelector<HTMLElement>(
      '[data-layout="desktop-workspace"]',
    );
    const sources = screen.getByRole('complementary', { name: 'Sources' });
    const content = screen.getByRole('region', {
      name: 'Sources panel content',
      hidden: true,
    });
    const search = screen.getByRole('textbox', {
      name: 'Search sources',
    }) as HTMLInputElement;
    const toggle = screen.getByRole('button', { name: 'Collapse Sources' });
    const expandedColumns = workspace?.style.gridTemplateColumns;

    fireEvent.change(search, { target: { value: 'Second' } });
    expect(screen.queryByText('First document')).toBeNull();
    expect(screen.getByText('Second document')).toBeTruthy();

    toggle.focus();
    fireEvent.click(toggle);

    expect(sources.getAttribute('data-panel-state')).toBe('collapsed');
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(toggle.getAttribute('aria-controls')).toBe(content.id);
    expect(content.hidden).toBe(true);
    expect(document.activeElement).toBe(toggle);
    expect(workspace?.style.gridTemplateColumns).not.toBe(expandedColumns);
    expect(search.value).toBe('Second');

    fireEvent.click(toggle);

    expect(sources.getAttribute('data-panel-state')).toBe('expanded');
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(content.hidden).toBe(false);
    expect(document.activeElement).toBe(toggle);
    expect(workspace?.style.gridTemplateColumns).toBe(expandedColumns);
    expect(screen.getByRole('textbox', { name: 'Search sources' })).toBe(search);
    expect(search.value).toBe('Second');
  });

  test('keeps one Sources panel mounted while the desktop sidebar changes shape', () => {
    // Each mount fetches the project list; after sign-out clears the project,
    // a remount sent that fetch without a session and logged a 401.
    vi.stubGlobal('matchMedia', vi.fn(() => ({
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })));
    render(createElement(Home));
    const search = screen.getByRole('textbox', { name: 'Search sources' });
    const toggle = screen.getByRole('button', { name: 'Collapse Sources' });

    fireEvent.click(toggle);
    fireEvent.click(toggle);
    expect(screen.getByRole('textbox', { name: 'Search sources' })).toBe(search);

    act(() => {
      useStore.setState({ currentProject: null, currentConversation: null });
    });
    expect(useStore.getState().fetchProjects).toHaveBeenCalledTimes(1);
  });

  test('drives the Studio collapse callback and restores the same focused control', () => {
    render(createElement(Home));
    const studio = screen.getByRole('complementary', { name: 'Studio' });
    const content = screen.getByRole('region', {
      name: 'Studio panel content',
      hidden: true,
    });
    const toggle = screen.getByRole('button', { name: 'Collapse Studio' });

    toggle.focus();
    fireEvent.click(toggle);

    expect(studio.getAttribute('data-panel-state')).toBe('collapsed');
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(toggle.getAttribute('aria-controls')).toBe(content.id);
    expect(content.hidden).toBe(true);
    expect(document.activeElement).toBe(toggle);

    fireEvent.click(toggle);

    expect(studio.getAttribute('data-panel-state')).toBe('expanded');
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(content.hidden).toBe(false);
    expect(document.activeElement).toBe(toggle);
  });

  test('uses a compact conversation header with a single New Conversation action', () => {
    render(createElement(Home));

    expect(screen.getByRole('heading', { name: 'Conversations' })).toBeTruthy();
    expect(screen.getAllByRole('button', { name: 'New Conversation' })).toHaveLength(1);
  });

  // There is no collapse toggle any more: collapsing hid the whole list and
  // read as the conversations disappearing. The list stays on screen.
  test('always shows the conversation list', () => {
    render(createElement(Home));
    const content = screen.getByRole('region', { name: 'Conversations panel content' });

    expect(content.hidden).toBe(false);
    expect(screen.queryByRole('button', { name: /(Collapse|Expand) conversations/ })).toBeNull();
  });

  test('releases center width when supporting panels collapse', () => {
    const collapsedState = desktopWorkspaceReducer(
      desktopWorkspaceReducer(initialDesktopWorkspaceState, {
        type: 'toggle-panel',
        panel: 'sources',
      }),
      { type: 'toggle-panel', panel: 'studio' },
    );
    const expanded = resolveDesktopWorkspaceMetrics(
      1024,
      initialDesktopWorkspaceState,
    );
    const collapsed = resolveDesktopWorkspaceMetrics(1024, collapsedState);

    expect(collapsed.sources).toBe(48);
    expect(collapsed.studio).toBe(48);
    expect(collapsed.center).toBe(744);
    expect(collapsed.center).toBeGreaterThan(expanded.center);
    expect(collapsed.total).toBe(1024);
  });
});

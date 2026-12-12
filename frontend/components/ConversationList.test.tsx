// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import type { Conversation, Project } from '@/lib/api';
import api from '@/lib/api';
import useStore from '@/store/useStore';
import ConversationList from './ConversationList';

const project: Project = {
  id: 'project-1',
  name: 'Project one',
  description: null,
  meta_json: {},
  created_at: '2026-10-25T00:00:00Z',
  updated_at: '2026-10-25T00:00:00Z',
  document_count: 0,
  conversation_count: 1,
  role: 'owner',
};

const conversation: Conversation = {
  id: 'conversation-1',
  project_id: project.id,
  title: 'Existing chat',
  created_at: '2026-10-25T00:00:00Z',
  updated_at: '2026-10-25T00:00:00Z',
  message_count: 1,
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useStore.getState().resetForTests();
});

describe('ConversationList', () => {
  it('does not create a blank conversation when New Conversation is clicked repeatedly', () => {
    const createConversation = vi.spyOn(api, 'createConversation').mockResolvedValue({
      ...conversation,
      id: 'conversation-new',
      title: 'New Conversation',
      message_count: 0,
    });
    useStore.setState({
      currentProject: project,
      currentConversation: conversation,
      conversations: [conversation],
    });
    render(<ConversationList />);
    const newConversationButton = screen.getByRole('button', { name: 'New Conversation' });

    fireEvent.click(newConversationButton);
    fireEvent.click(newConversationButton);

    expect(createConversation).not.toHaveBeenCalled();
    expect(useStore.getState().currentConversation).toBeNull();
    expect(useStore.getState().conversations).toEqual([conversation]);
  });

  it('keeps the rename field open while an input method handles Escape or Enter', async () => {
    const update = vi.spyOn(api, 'updateConversation').mockResolvedValue({
      ...conversation, title: '天文筆記',
    });
    useStore.setState({ currentProject: project, conversations: [conversation] });
    render(<ConversationList />);
    fireEvent.click(screen.getByRole('button', { name: 'Rename conversation' }));
    const title = screen.getByRole('textbox');
    fireEvent.change(title, { target: { value: '天文' } });

    fireEvent.keyDown(title, { key: 'Escape', isComposing: true });
    expect(screen.getByRole('textbox')).toBe(title);
    fireEvent.keyDown(title, { key: 'Enter', isComposing: true });
    expect(update).not.toHaveBeenCalled();

    fireEvent.change(title, { target: { value: '天文筆記' } });
    fireEvent.keyDown(title, { key: 'Enter' });
    expect(await screen.findByText('天文筆記')).toBeTruthy();
    expect(update).toHaveBeenCalledExactlyOnceWith(conversation.id, '天文筆記');
  });

  it('lets keyboard users open a conversation before its edit actions', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'getMessages').mockResolvedValue([]);
    useStore.setState({ currentProject: project, conversations: [conversation] });
    render(<ConversationList />);

    screen.getByRole('button', { name: 'New Conversation' }).focus();
    await user.tab();
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Existing chat' }));
    await user.tab();
    await user.keyboard('{Enter}{Escape}');
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Rename conversation' }));
    await user.tab({ shift: true });
    await user.keyboard('{Enter}');
    expect(useStore.getState().currentConversation?.id).toBe(conversation.id);
  });

  it('reports a chosen or new conversation so a drawer can close (#249)', () => {
    vi.spyOn(api, 'getMessages').mockResolvedValue([]);
    useStore.setState({
      currentProject: project,
      currentConversation: null,
      conversations: [conversation],
    });
    const chosen = vi.fn();
    render(<ConversationList onConversationChosen={chosen} />);

    fireEvent.click(screen.getByText('Existing chat'));
    expect(useStore.getState().currentConversation?.id).toBe(conversation.id);
    expect(chosen).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'New Conversation' }));
    expect(chosen).toHaveBeenCalledTimes(2);
  });
});

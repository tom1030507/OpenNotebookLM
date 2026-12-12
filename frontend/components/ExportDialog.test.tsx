// @vitest-environment jsdom

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import api from '@/lib/api';
import ExportDialog from './ExportDialog';

const downloads: string[] = [];

beforeEach(() => {
  downloads.length = 0;
  class TestURL extends URL {
    static createObjectURL = vi.fn(() => 'blob:export');
    static revokeObjectURL = vi.fn();
  }
  vi.stubGlobal('URL', TestURL);
  vi.spyOn(api, 'exportConversation').mockResolvedValue(new Blob(['# Export']));
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function click(
    this: HTMLAnchorElement,
  ) {
    downloads.push(this.download);
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('ExportDialog', () => {
  it('keeps the two-second deadline when the parent renders again', async () => {
    vi.useFakeTimers();
    const close = vi.fn();
    const dialog = () => (
      <ExportDialog type="project" id="project-1" name="Notes" onClose={() => close()} />
    );
    vi.spyOn(api, 'exportProject').mockResolvedValue(new Blob(['# Notes']));
    const { rerender } = render(dialog());
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Export' }));
    });

    vi.advanceTimersByTime(1500);
    rerender(dialog());
    vi.advanceTimersByTime(499);
    expect(close).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(close).toHaveBeenCalledTimes(1);
  });

  it('cancels automatic dismissal when a successful export is closed early', async () => {
    vi.useFakeTimers();
    const onClose = vi.fn();
    const { unmount } = render(
      <ExportDialog type="conversation" id="conversation-1" name="Notes" onClose={onClose} />,
    );
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Export' }));
    });
    expect(screen.getByText('Exported!')).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: 'Close export dialog' }));
    unmount();
    await vi.runAllTimersAsync();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('keeps Unicode in filenames and maps Markdown to .md', async () => {
    render(
      <ExportDialog
        type="conversation"
        id="conversation-1"
        name={'光反應會產生什麼？/ draft\u0007'}
        onClose={() => undefined}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Export' }));

    await waitFor(() => expect(downloads).toEqual(['光反應會產生什麼？_ draft_.md']));
  });

  it('keeps the selected extension for JSON exports', async () => {
    render(
      <ExportDialog
        type="conversation"
        id="conversation-1"
        name="Research notes"
        onClose={() => undefined}
      />,
    );

    fireEvent.click(screen.getByRole('radio', { name: /JSON/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Export' }));

    await waitFor(() => expect(downloads).toEqual(['Research notes.json']));
    expect(api.exportConversation).toHaveBeenCalledWith('conversation-1', 'json');
  });
});

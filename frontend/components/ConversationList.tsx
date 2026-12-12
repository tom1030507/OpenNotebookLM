'use client';

import React, { useState } from 'react';
import toast from 'react-hot-toast';
import { confirmAction } from '@/lib/dialogs';
import { 
  Plus, 
  Trash2, 
  Edit2, 
  Check, 
  X,
} from 'lucide-react';
import useStore from '@/store/useStore';
import { parseApiTimestamp } from '@/lib/datetime';
import { formatDistanceToNow } from 'date-fns';

interface ConversationListProps {
  /**
   * Set when the list shares the desktop sidebar with Sources. It then sizes to
   * its content (capped by its slot) instead of filling a column of its own,
   * so collapsing it hands the height back to Sources.
   */
  embedded?: boolean;
  /** Called after the reader opens a conversation or starts a new one. */
  onConversationChosen?: () => void;
}

export default function ConversationList({
  embedded = false,
  onConversationChosen,
}: ConversationListProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const restoreRenameFocus = React.useRef<string | null>(null);
  
  const {
    conversations,
    currentConversation,
    currentProject,
    selectConversation,
    beginNewConversation,
    updateConversation,
    deleteConversation,
  } = useStore();

  const handleEdit = (id: string, currentTitle: string) => {
    setEditingId(id);
    setEditTitle(currentTitle);
  };

  const finishEdit = () => {
    restoreRenameFocus.current = editingId;
    setEditingId(null);
    setEditTitle('');
  };

  const handleSaveEdit = async () => {
    if (!editingId || !editTitle.trim()) return;
    
    try {
      await updateConversation(editingId, editTitle.trim());
      finishEdit();
    } catch (error) {
      console.error('Failed to update conversation:', error);
    }
  };

  const handleDelete = async (id: string) => {
    if (await confirmAction({
      title: 'Delete this conversation?',
      message: 'Its questions and answers are deleted with it.',
      confirmLabel: 'Delete',
      danger: true,
    })) {
      try {
        await deleteConversation(id);
      } catch (error) {
        console.error('Failed to delete conversation:', error);
      }
    }
  };

  const handleNewConversation = () => {
    if (!currentProject) {
      toast.error('Please select a project first');
      return;
    }

    beginNewConversation();
    onConversationChosen?.();
  };

  // Group conversations by date
  const groupedConversations = React.useMemo(() => {
    const groups: { [key: string]: typeof conversations } = {
      Today: [],
      Yesterday: [],
      'This Week': [],
      'This Month': [],
      Older: [],
    };

    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const yesterday = new Date(today);
    yesterday.setDate(yesterday.getDate() - 1);
    const weekAgo = new Date(today);
    weekAgo.setDate(weekAgo.getDate() - 7);
    const monthAgo = new Date(today);
    monthAgo.setMonth(monthAgo.getMonth() - 1);

    conversations.forEach(conv => {
      const convDate = parseApiTimestamp(conv.created_at);
      
      if (convDate >= today) {
        groups.Today.push(conv);
      } else if (convDate >= yesterday) {
        groups.Yesterday.push(conv);
      } else if (convDate >= weekAgo) {
        groups['This Week'].push(conv);
      } else if (convDate >= monthAgo) {
        groups['This Month'].push(conv);
      } else {
        groups.Older.push(conv);
      }
    });

    // Remove empty groups
    Object.keys(groups).forEach(key => {
      if (groups[key].length === 0) {
        delete groups[key];
      }
    });

    return groups;
  }, [conversations]);

  if (!currentProject) {
    return null;
  }

  return (
    <div
      className={`w-full min-w-0 overflow-hidden bg-[var(--sidebar-bg)] flex flex-col ${
        embedded ? 'min-h-0 max-h-full' : 'h-full border-l border-[var(--border)]'
      }`}
    >
      {/* Header */}
      <div className="px-4 py-3">
        <div className="flex items-center justify-between">
          {/* No collapse toggle. In the sidebar, collapsing hid the whole list
              and dropped its header to the window's bottom edge, which read as
              the conversations vanishing; in the drawer the list is the only
              content, so collapsing emptied it. The list is capped by its slot
              and scrolls instead. */}
          <h3 className="panel-heading truncate">Conversations</h3>
          {/* One quiet control in both states. Add Source and Send are the
              screen's filled actions; a third black button here competed with
              them for the first click. */}
          <button
            onClick={handleNewConversation}
            aria-label="New Conversation"
            title="New Conversation"
            className="flex h-8 items-center gap-2 rounded-md px-2 text-xs font-medium text-[var(--muted-foreground)] hover:bg-[var(--muted)] hover:text-[var(--foreground)] transition-base"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>New</span>
          </button>
        </div>
      </div>

      {/* Conversations List */}
      <div
        id="conversation-panel-content"
        role="region"
        aria-label="Conversations panel content"
        className="min-h-0 flex-1 overflow-y-auto px-2 pb-2"
      >
          {Object.keys(groupedConversations).length === 0 ? (
            <div className="px-2 py-2 text-xs text-[var(--muted-foreground)]">
              <p>No conversations yet</p>
              <p className="mt-0.5">Start a new chat to begin</p>
            </div>
          ) : (
            <div className="space-y-3">
              {Object.entries(groupedConversations).map(([group, convs]) => (
                <div key={group}>
                  <h4 className="text-xs text-[var(--muted-foreground)] mb-1 px-2">
                    {group}
                  </h4>
                  <div className="space-y-1">
                    {convs.map(conv => (
                      <div
                        key={conv.id}
                        className={`group relative rounded-lg transition-base ${
                          currentConversation?.id === conv.id
                            ? 'bg-[var(--accent-bg)]'
                            : 'hover:bg-[var(--muted)]'
                        }`}
                      >
                        {editingId === conv.id ? (
                          <div className="flex items-center gap-1 p-2">
                            <input
                              type="text"
                              aria-label="Conversation name"
                              value={editTitle}
                              onChange={(e) => setEditTitle(e.target.value)}
                              onKeyDown={(e) => {
                                // Let Escape cancel a candidate or edit without dismissing the drawer.
                                if (e.key === 'Escape') e.stopPropagation();
                                if (e.nativeEvent.isComposing) return;
                                if (e.key === 'Enter') handleSaveEdit();
                                if (e.key === 'Escape') finishEdit();
                              }}
                              className="min-w-0 flex-1 px-2 py-1 text-xs bg-[var(--card)] border border-[var(--input)] rounded focus:outline-none focus:ring-1 focus:ring-[var(--ring)]"
                              autoFocus
                            />
                            <button
                              onClick={handleSaveEdit}
                              aria-label="Save conversation name"
                              title="Save conversation name"
                              className="p-1 text-[var(--success)] hover:bg-[var(--muted)] rounded"
                            >
                              <Check className="w-3 h-3" />
                            </button>
                            <button
                              onClick={finishEdit}
                              aria-label="Cancel rename"
                              title="Cancel rename"
                              className="p-1 text-[var(--muted-foreground)] hover:bg-[var(--muted)] rounded"
                            >
                              <X className="w-3 h-3" />
                            </button>
                          </div>
                        ) : (
                          <div className="flex items-center">
                            <button
                              type="button"
                              aria-label={conv.title}
                              aria-current={currentConversation?.id === conv.id ? 'true' : undefined}
                              onClick={() => {
                                selectConversation(conv);
                                onConversationChosen?.();
                              }}
                              className="min-w-0 flex-1 rounded-lg px-2 py-1 text-left"
                            >
                              <span className="block truncate text-sm" title={conv.title}>
                                {conv.title}
                              </span>
                              <span className="mt-0.5 block truncate text-xs text-[var(--muted-foreground)]">
                                {formatDistanceToNow(parseApiTimestamp(conv.created_at), { addSuffix: true })}
                              </span>
                            </button>

                            {/* Touch has no hover, so the actions need their own space beside the title. */}
                            <div className={`absolute right-2 top-2 flex items-center gap-1 rounded pl-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 pointer-coarse:static pointer-coarse:mr-2 pointer-coarse:bg-transparent pointer-coarse:opacity-100 ${
                              currentConversation?.id === conv.id
                                ? 'bg-[var(--accent-bg)]'
                                : 'bg-[var(--muted)]'
                            }`}>
                              <button
                                ref={(button) => {
                                  if (!button || restoreRenameFocus.current !== conv.id) return;
                                  restoreRenameFocus.current = null;
                                  // Removing the editor drops focus out of the drawer unless the user moved it.
                                  if (document.activeElement === document.body) button.focus();
                                }}
                                onClick={() => handleEdit(conv.id, conv.title)}
                                className="p-1 hover:bg-[var(--muted)] rounded"
                                aria-label="Rename conversation"
                                title="Rename conversation"
                              >
                                <Edit2 className="w-3 h-3" />
                              </button>
                              <button
                                onClick={() => handleDelete(conv.id)}
                                className="p-1 hover:bg-[var(--card)] text-[var(--error)] rounded"
                                aria-label="Delete conversation"
                                title="Delete conversation"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
      </div>
    </div>
  );
}

import { test, expect } from '../support/fixtures.js';
import { completeStreamQuery } from '../support/api.js';
import { runtime } from '../support/runtime.js';
import { answerSources, setupReadyUrlWorkspace, setupWorkspace } from '../support/ui.js';

test('answers from a ready source and persists messages and citation after reload', async ({
  api,
  page,
}, testInfo) => {
  const { project, documentId } = await setupReadyUrlWorkspace(
    api,
    page,
    testInfo,
    'cited-chat',
  );
  const question = 'What is the observatory access code?';

  await page.getByPlaceholder('Ask anything about your sources...').fill(question);
  const queryResponse = page.waitForResponse(
    (response) => response.url() === `${runtime.browserApiUrl}/query/stream`
      && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Send message' }).click();
  const rawResponse = await queryResponse;
  expect(rawResponse.status()).toBe(200);
  const streamBody = await rawResponse.text();
  expect(streamBody.indexOf('event: token')).toBeLessThan(streamBody.indexOf('event: complete'));
  const result = completeStreamQuery(streamBody);
  expect(result.message_id).not.toBeNull();

  expect(result.model_used).toBe('fallback');
  expect(result.answer).toContain('ORBIT-7319');
  expect(result.sources.some((source) => (
    source.document_id === documentId
    && source.document_title === 'E2E Observatory Field Notes'
    && typeof source.text_preview === 'string'
    && source.text_preview.includes('ORBIT-7319')
  ))).toBe(true);

  const conversationId = result.conversation_id;
  expect(conversationId).not.toBeNull();
  if (!conversationId) {
    throw new Error('The successful query did not return a conversation id.');
  }

  // The question is also the conversation title, so the banner and the
  // conversation list repeat it; only the chat message lives in main.
  await expect(page.getByRole('main').getByText(question, { exact: true })).toBeVisible();
  // The UI renders Markdown and compact citation controls; persisted text
  // retains the provider's labels and is checked separately below.
  const renderedAnswer = page.getByRole('main').locator('.prose').last();
  await expect(renderedAnswer).toContainText('ORBIT-7319');
  const citation = renderedAnswer.getByRole('button', { name: 'Preview source 1', exact: true });
  await expect(citation).toHaveText('[1]');
  await citation.hover();
  const preview = page.getByRole('tooltip');
  await expect(preview).toContainText('E2E Observatory Field Notes');
  await expect(preview).toContainText('ORBIT-7319');
  await page.keyboard.press('Escape');
  await expect(preview).toBeHidden();
  const sourcesPanel = answerSources(page);
  await expect(sourcesPanel).toContainText('E2E Observatory Field Notes');

  // The browser titles a new conversation with the first 100 characters of
  // its first question before it issues /api/query/stream.
  const conversationTitle = question;
  const listReloaded = page.waitForResponse(
    (response) => response.url() === `${runtime.browserApiUrl}/projects/${project.id}/conversations`
      && response.request().method() === 'GET',
  );
  await page.reload();
  expect((await listReloaded).status()).toBe(200);

  const conversationItem = page
    .getByRole('region', { name: 'Conversations panel content' })
    .getByText(conversationTitle, { exact: true });
  await expect(conversationItem).toBeVisible();
  const detailReloaded = page.waitForResponse(
    (response) => response.url() === `${runtime.browserApiUrl}/conversations/${conversationId}`
      && response.request().method() === 'GET',
  );
  await conversationItem.click();
  expect((await detailReloaded).status()).toBe(200);

  await expect(page.getByRole('main').getByText(question, { exact: true })).toBeVisible();
  await expect(renderedAnswer).toContainText('ORBIT-7319');
  await expect(citation).toHaveText('[1]');
  await citation.hover();
  await expect(preview).toContainText('ORBIT-7319');
  await page.keyboard.press('Escape');
  await expect(preview).toBeHidden();
  await expect(sourcesPanel).toContainText('E2E Observatory Field Notes');

  const persisted = await api.conversation(conversationId);
  expect(persisted.messages.map((message) => message.role)).toEqual(['user', 'assistant']);
  const userMessage = persisted.messages.find((message) => message.role === 'user');
  const assistantMessage = persisted.messages.find((message) => message.role === 'assistant');
  expect(userMessage?.text).toBe(question);
  if (!assistantMessage) {
    throw new Error('The queried conversation did not persist an assistant message.');
  }
  expect(assistantMessage.text).toBe(result.answer);
  expect(assistantMessage.citations).toEqual(result.sources);
});

test.describe('touch conversations', () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 844 } });

  test('shows row actions without hover and keeps them separate from opening a chat', async ({
    api, page,
  }, testInfo) => {
    const { project } = await setupWorkspace(api, page, testInfo, 'touch-chat');
    await api.createConversation(project.id, 'Friday observations');
    await page.reload();
    await page.getByRole('button', { name: 'Open Conversations panel' }).tap();
    const drawer = page.getByRole('dialog', { name: 'Conversations panel' });
    for (const name of ['Rename conversation', 'Delete conversation']) {
      const action = drawer.getByRole('button', { name });
      // Playwright considers transparent controls visible even at opacity zero.
      expect(await action.evaluate((button) => button.checkVisibility({ checkOpacity: true }))).toBe(true);
    }

    const rename = drawer.getByRole('button', { name: 'Rename conversation' });
    await rename.tap();
    const title = drawer.getByRole('textbox', { name: 'Conversation name' });
    await title.dispatchEvent('keydown', { key: 'Escape', isComposing: true });
    await expect(title).toBeVisible();
    await title.press('Escape');
    await expect(rename).toBeFocused();

    await rename.tap();
    await title.fill('Saturday observations');
    await title.press('Enter');
    await expect(rename).toBeFocused();
    await drawer.getByRole('button', { name: 'Saturday observations' }).tap();
    await expect(drawer).toBeHidden();
  });
});

test('renames, selects, and deletes conversations without creating blank ones', async ({ api, page }, testInfo) => {
  const { project } = await setupWorkspace(api, page, testInfo, 'conversation-crud');
  const conversationsUrl = `${runtime.browserApiUrl}/projects/${project.id}/conversations`;
  // New Conversation only clears the chat; the first question creates the
  // conversation, which the cited-chat test above covers end to end.
  const conversationCreations: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url() === conversationsUrl) {
      conversationCreations.push(request.url());
    }
  });
  const first = await api.createConversation(project.id, 'First E2E Conversation');
  await api.createConversation(project.id, 'Second E2E Conversation');
  const listLoaded = page.waitForResponse(
    (response) => response.url() === conversationsUrl && response.request().method() === 'GET',
  );
  await page.reload();
  expect((await listLoaded).status()).toBe(200);

  const panel = page.getByRole('region', { name: 'Conversations panel content' });
  const initialTitle = panel.getByText('First E2E Conversation', { exact: true });
  await expect(initialTitle).toBeVisible();
  const initialActionContainer = initialTitle.locator('..').locator('..');
  await initialActionContainer.hover();
  await initialActionContainer.getByRole('button', { name: 'Rename conversation' }).click();
  const editingInput = panel.locator('input[type="text"]');
  const editingRow = editingInput.locator('..');
  const renamedResponse = page.waitForResponse(
    (response) => response.url() === `${runtime.browserApiUrl}/conversations/${first.id}`
      && response.request().method() === 'PUT',
  );
  await editingInput.fill('Renamed E2E Conversation');
  await editingRow.getByRole('button', { name: 'Save conversation name' }).click();
  expect((await renamedResponse).status()).toBe(200);
  await expect(panel.getByText('Renamed E2E Conversation', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'New Conversation', exact: true }).click();

  const selectedResponse = page.waitForResponse(
    (response) => response.url() === `${runtime.browserApiUrl}/conversations/${first.id}`
      && response.request().method() === 'GET',
  );
  const renamedTitle = panel.getByText('Renamed E2E Conversation', { exact: true });
  await renamedTitle.click();
  const selected = await selectedResponse;
  expect(selected.status()).toBe(200);
  expect((await selected.json() as { title: string | null }).title).toBe('Renamed E2E Conversation');

  const renamedActionContainer = renamedTitle.locator('..').locator('..');
  const deletedResponse = page.waitForResponse(
    (response) => response.url() === `${runtime.browserApiUrl}/conversations/${first.id}`
      && response.request().method() === 'DELETE',
  );
  await renamedActionContainer.hover();
  await renamedActionContainer.getByRole('button', { name: 'Delete conversation' }).click();
  await page.getByRole('dialog', { name: 'Delete this conversation?' })
    .getByRole('button', { name: 'Delete', exact: true }).click();
  expect((await deletedResponse).status()).toBe(200);
  await expect(panel.getByText('Renamed E2E Conversation', { exact: true })).toHaveCount(0);
  expect((await api.listConversations(project.id)).map((conversation) => conversation.id))
    .not.toContain(first.id);
  expect(conversationCreations).toEqual([]);
});

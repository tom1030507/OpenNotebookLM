/**
 * Build the Content-Security-Policy sent with every page.
 *
 * The workspace shows text other people wrote: sources, and answers a model
 * derived from them. The session token is readable by scripts on the page, so an
 * injected script must not run, and nothing on the page may reach another site.
 *
 * @param nonce Unpredictable value for this one response. Next.js finds it in the
 *   policy while rendering and puts it on its own script tags.
 * @param development Whether this is `next dev`, where React evaluates code to
 *   rebuild server error stacks.
 * @returns The header value.
 */
export const contentSecurityPolicy = (nonce: string, development: boolean): string => {
  // Not 'strict-dynamic', which Next.js suggests: it lets any running script add
  // scripts from anywhere, and all of this app's come from its own origin.
  const scripts = ["'self'", `'nonce-${nonce}'`];
  if (development) {
    scripts.push("'unsafe-eval'");
  }

  return Object.entries({
    'default-src': ["'self'"],
    'script-src': scripts,
    // React, KaTeX and the toasts set style attributes and tags at run time.
    'style-src': ["'self'", "'unsafe-inline'"],
    // No other site: fetching a Markdown image sends its address to whoever
    // wrote it, and a manipulated answer can put your sources in that address.
    'img-src': ["'self'", 'blob:', 'data:'],
    'media-src': ["'self'", 'blob:'],
    'font-src': ["'self'"],
    'connect-src': ["'self'"],
    // PDF previews are blob URLs, and YouTube sources play in YouTube's player.
    'frame-src': ['blob:', 'https://www.youtube.com'],
    'object-src': ["'none'"],
    'base-uri': ["'none'"],
    'form-action': ["'self'"],
    'frame-ancestors': ["'none'"],
  }).map(([directive, sources]) => `${directive} ${sources.join(' ')}`).join('; ');
};

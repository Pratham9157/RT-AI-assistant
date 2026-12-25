/**
 * Build and test settings for RT's window.
 *
 * `npm run build` type-checks the code and writes the finished window to rt/page. It belongs to the
 * Python package there, so an installed RT contains it. The Python core serves it on 127.0.0.1.
 */
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

/**
 * Adds a content security policy to the built page.
 *
 * Why: this window can approve actions on the PC and shows text from web pages. If a bug ever let
 * that text become code, this rule stops the browser from running it or sending data elsewhere.
 * It is left out in development because Vite's live reload needs inline scripts.
 */
function contentSecurityPolicy(): Plugin {
  const policy = [
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "font-src 'self'",
    "img-src 'self'",
    "connect-src 'self'", // Covers the live connection to the core, which is on the same address.
    "base-uri 'none'",
    "form-action 'none'",
  ].join('; ')
  return {
    name: 'rt-content-security-policy',
    apply: 'build',
    transformIndexHtml: () => [
      {
        tag: 'meta',
        attrs: { 'http-equiv': 'Content-Security-Policy', content: policy },
        injectTo: 'head-prepend',
      },
    ],
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), contentSecurityPolicy()],
  // WebView2 updates itself with Edge, so the code does not need rewriting for old browsers.
  // Vite empties a folder outside ui/ only if told to. Without that, files of old builds would stay.
  build: { target: 'chrome120', assetsInlineLimit: 0, outDir: '../rt/page', emptyOutDir: true },
  // jsdom gives tests a pretend page, so buttons and focus can be checked without a browser.
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
})

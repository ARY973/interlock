import { ScrollViewStyleReset } from 'expo-router/html';
import type { PropsWithChildren } from 'react';

/**
 * The web document shell. Runs at build time only.
 *
 * IBM Plex is loaded here: Plex Sans for anything a person wrote, Plex Mono
 * for machine values. Both have genuine instrumentation heritage, which is the
 * register this interface is written in.
 */
export default function Root({ children }: PropsWithChildren) {
  return (
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        <meta httpEquiv="X-UA-Compatible" content="IE=edge" />
        <meta name="viewport" content="width=device-width, initial-scale=1, shrink-to-fit=no" />
        <meta name="theme-color" content="#182027" />
        <title>Interlock</title>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap"
        />
        <ScrollViewStyleReset />
        <style dangerouslySetInnerHTML={{ __html: `
          body { background-color: #182027; }
          /* Keyboard focus must stay visible; the panel is dark, so use the text colour. */
          :focus-visible { outline: 2px solid #D7E0E6; outline-offset: 1px; }
          @media (prefers-reduced-motion: reduce) {
            * { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
          }
        ` }} />
      </head>
      <body>{children}</body>
    </html>
  );
}

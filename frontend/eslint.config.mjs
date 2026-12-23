import { defineConfig, globalIgnores } from 'eslint/config';
import nextVitals from 'eslint-config-next/core-web-vitals';
import nextTypescript from 'eslint-config-next/typescript';

export default defineConfig([
  ...nextVitals,
  ...nextTypescript,
  {
    rules: {
      // Both arrived with eslint-config-next 16 and flag 41 places that worked
      // before it. They describe what the React Compiler needs, which this app
      // does not use. Turn them on together with moving that code.
      'react-hooks/refs': 'off',
      'react-hooks/set-state-in-effect': 'off',
      // The two full page loads are deliberate: ending a session and recovering
      // from a crash both have to drop everything the page holds in memory.
      '@next/next/no-location-assign-relative-destination': 'off',
    },
  },
  globalIgnores(['.next/**', 'out/**', 'build/**', 'coverage/**', 'next-env.d.ts']),
]);

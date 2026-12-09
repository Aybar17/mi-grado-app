import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    include: ['tests/js/**/*.test.mjs'],
    environment: 'node',
    coverage: {
      provider: 'v8',
      // storage.js se carga con new Function y no se instrumenta; sus pruebas están en storage.test.mjs.
      include: ['web/app/core.js', 'flujo-estudio.js'],
      reporter: ['text', 'json-summary'],
    },
  },
});

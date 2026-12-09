import js from '@eslint/js';
import globals from 'globals';

// Los archivos del navegador son scripts clásicos que comparten globales entre sí
// (panel-template.html los carga en orden); las pruebas son módulos ES o CommonJS.
// Globales definidas en panel-template.html, interfaz.js, materiales-ui.js y team-ui.js.
const shared = Object.fromEntries([
  'esc', 'D', 'toast', 'today', 'showView', 'activeView', 'displayView', 'viewMeta', 'copyText',
  'syncLive', 'patchHTML', 'GradeBook', 'StudyFlow', 'BookStorage', 'StudyUI', 'StudyReferences',
  'PanelTeamUI', 'PanelCore',
].map(name => [name, 'readonly']));

export default [
  { ignores: ['node_modules/', 'coverage/', 'output/', 'runtime/', '.venv/'] },
  js.configs.recommended,
  {
    files: ['*.js', 'web/app/*.js'],
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: 'script',
      globals: { ...globals.browser, ...globals.commonjs, ...shared },
    },
    rules: {
      // Los módulos del panel se exponen como const globales (PanelExtra, PanelTeamUI…).
      'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none', varsIgnorePattern: '^Panel' }],
      // Las validaciones rechazan a propósito caracteres de control en rutas.
      'no-control-regex': 'off',
    },
  },
  {
    files: ['web/app/sw.js'],
    languageOptions: { globals: { ...globals.serviceworker } },
  },
  {
    files: ['tests/**/*.cjs'],
    languageOptions: { sourceType: 'commonjs', globals: { ...globals.node, ...globals.browser } },
  },
  {
    files: ['tests/js/**/*.mjs', '*.mjs'],
    languageOptions: { sourceType: 'module', globals: { ...globals.node } },
  },
];

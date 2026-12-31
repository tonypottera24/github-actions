import js from '@eslint/js';
import globals from 'globals';

export default [
  {
    ignores: ['**/.venv/**', '**/dist/**', '**/.build/**', '**/vendor/**', '**/target/**'],
  },
  js.configs.recommended,
  {
    files: ['**/*.{js,mjs,cjs}'],
    languageOptions: {
      globals: globals.node,
    },
  },
];

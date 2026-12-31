import commonjs from '@rollup/plugin-commonjs';
import json from '@rollup/plugin-json';
import { nodeResolve } from '@rollup/plugin-node-resolve';
export default {
  input: { main: '.build/src/main.js', post: '.build/src/post.js' },
  output: {
    dir: 'dist',
    format: 'es',
    banner: '// Includes rust-cache 2.9.3 (LGPL-3.0-only); see vendor/LICENSE and NOTICE.md.',
  },
  plugins: [nodeResolve({ preferBuiltins: true }), commonjs(), json()],
};

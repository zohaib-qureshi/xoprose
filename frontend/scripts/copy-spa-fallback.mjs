// Copies dist/index.html to dist/404.html so GitHub Pages serves the SPA for /mobile.
import fs from 'node:fs';

fs.copyFileSync('dist/index.html', 'dist/404.html');

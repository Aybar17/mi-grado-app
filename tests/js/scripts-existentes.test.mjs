// Las baterías históricas (node tests/*.cjs) siguen siendo válidas: se ejecutan aquí
// para que un fallo aparezca en el mismo informe que el resto de pruebas.
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { describe, it } from 'vitest';
import { ROOT } from './load.mjs';

describe.each(['tests/web-core.cjs', 'tests/frontend.cjs'])('%s', (script) => {
  it('pasa todas sus comprobaciones', () => {
    execFileSync(process.execPath, [path.join(ROOT, script)], { cwd: ROOT, stdio: 'pipe' });
  });
});

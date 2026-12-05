// Shared by the browser tests so they also run on Windows (tools/ci_local.py), not only on CI's Linux.
import './ci-annotate.mjs';   // on GitHub Actions: a failing test's error also shows as an annotation
import fs from 'node:fs';
import path from 'node:path';

// The Python the tests start the app with: PYTHON when set (tools/ci_local.py sets it), else python3 as on CI.
export const PY = process.env.PYTHON || 'python3';

// A stand-in game program that runs this Python code (sys.argv[1:] are the arguments it was started with). On Linux and
// macOS: `file` itself, a script with a #! line. On Windows, which only starts real programs and .cmd/.bat files: the code
// goes next to it as a .py and a .cmd of the same name starts it. -> the path to give the app as the game's program.
export function stubProgram(file, code) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  if (process.platform !== 'win32') {
    fs.writeFileSync(file, `#!/usr/bin/env python3\n${code}`);
    fs.chmodSync(file, 0o755);
    return file;
  }
  const base = file.replace(/\.[^.\\/]*$/, '');
  fs.writeFileSync(`${base}.py`, code);
  fs.writeFileSync(`${base}.cmd`, `@"${PY}" "%~dp0${path.basename(base)}.py" %*\r\n`);
  return `${base}.cmd`;
}

import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { join, resolve } from 'node:path';

export const VISION_PACKAGE_ROOT = resolve(import.meta.dirname, '../../packages/vision-inspection');
const SETUP_ERROR = 'Vision API unavailable. Run uv sync --project packages/vision-inspection --locked and reconnect.';

export function createVisionPortReader() {
  let line = '';
  return (chunk) => {
    if (line.length + chunk.length > 8) throw new Error(SETUP_ERROR);
    line += chunk.toString('latin1');
    // Python stdout uses CRLF on Windows. A trailing CR can arrive before its LF.
    if (!/^[0-9]*\r?\n?$/.test(line)) throw new Error(SETUP_ERROR);
    if (!line.endsWith('\n')) return null;
    const port = Number(line.trimEnd());
    if (port < 1 || port > 65535) throw new Error(SETUP_ERROR);
    return port;
  };
}

export function createStudioVisionService({
  packageRoot = VISION_PACKAGE_ROOT,
  dataDir = process.env.MVS_DATA_DIR || join(packageRoot, 'data'),
} = {}) {
  let worker = null;
  let disposed = false;

  function start() {
    const token = randomBytes(32).toString('hex');
    const python = process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python';
    const child = spawn(join(packageRoot, '.venv', python), [join(packageRoot, 'scripts/studio_service.py')], {
      cwd: packageRoot,
      env: { ...process.env, MVS_DATA_DIR: resolve(dataDir), MVS_STUDIO_BRIDGE_TOKEN: token },
      stdio: ['pipe', 'pipe', 'inherit'],
    });
    // A child can exit before Node has a chance to signal EOF during shutdown.
    child.stdin.on('error', () => {});
    const closed = new Promise((done) => child.once('close', done));
    const ready = new Promise((done, reject) => {
      const receivePort = createVisionPortReader();
      function fail() {
        clearTimeout(timer);
        reject(new Error(SETUP_ERROR));
      }
      const timer = setTimeout(() => { child.kill('SIGKILL'); fail(); }, 30_000);
      child.once('error', fail);
      child.once('close', fail);
      function readPort(chunk) {
        let port;
        try {
          port = receivePort(chunk);
        } catch {
          child.kill();
          fail();
          return;
        }
        if (port === null) return;
        clearTimeout(timer);
        child.stdout.off('data', readPort);
        child.stdout.resume();
        done({ port, token });
      }
      child.stdout.on('data', readPort);
    });
    const current = { child, ready, closed };
    void closed.then(() => { if (worker === current) worker = null; });
    return current;
  }

  return {
    endpoint() {
      if (disposed) throw new Error('Vision service has stopped.');
      worker ??= start();
      return worker.ready;
    },
    async dispose() {
      disposed = true;
      if (!worker) return;
      const { child, closed } = worker;
      child.stdin.end();
      const timeout = setTimeout(() => child.kill('SIGKILL'), 3_000);
      timeout.unref();
      await closed;
      clearTimeout(timeout);
    },
  };
}

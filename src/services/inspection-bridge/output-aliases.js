import { realpath, stat } from 'node:fs/promises';
import { resolve } from 'node:path';

async function fileIdentity(path, optional) {
  try {
    const [canonical, info] = await Promise.all([realpath(path), stat(path, { bigint: true })]);
    return { path: canonical, device: info.dev, inode: info.ino };
  } catch (error) {
    if (optional && error.code === 'ENOENT') return { path: resolve(path) };
    throw error;
  }
}

function aliases(left, right) {
  return left.path === right.path || (left.inode !== undefined && left.inode !== 0n
    && left.device === right.device && left.inode === right.inode);
}

export async function assertDistinctOutputs(inputPaths, outputPaths) {
  const inputs = await Promise.all(inputPaths.map(path => fileIdentity(path, false)));
  const outputs = await Promise.all(outputPaths.map(path => fileIdentity(path, true)));
  for (const [index, output] of outputs.entries()) {
    if (inputs.some(input => aliases(input, output))) throw new Error('An output would overwrite an input.');
    if (outputs.slice(0, index).some(previous => aliases(previous, output))) throw new Error('Output paths alias the same file.');
  }
}

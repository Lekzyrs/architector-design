import {build} from 'esbuild';
import {cp, mkdir, mkdtemp, readdir, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {execFileSync} from 'node:child_process';

const out = await mkdtemp(join(tmpdir(), 'architector-board-'));
try {
  const {metafile} = await build({
    metafile: true,
    entryPoints: ['sdk.js'], outdir: out, bundle: true, splitting: true,
    conditions: ['production'], format: 'esm', minify: true, legalComments: 'eof', chunkNames: 'chunks/[name]-[hash]',
    define: {'process.env.NODE_ENV': '"production"', 'import.meta.env.MODE': '"production"',
      'import.meta.env.PROD': 'true', 'import.meta.env.DEV': 'false'},
    external: ['./fonts/*'], loader: {'.woff2':'file'}
  });
  await cp('node_modules/@excalidraw/excalidraw/dist/prod/fonts', join(out, 'fonts'), {recursive:true});
  const dependencies = new Set();
  for (const input of Object.keys(metafile.inputs)) {
    const match = input.match(/^(.*node_modules\/(?:@[^/]+\/)?[^/]+)\//);
    if (match) dependencies.add(match[1]);
  }
  for (const dependency of dependencies) {
    const target = join(out, 'licenses', dependency.slice(dependency.lastIndexOf('node_modules/') + 13));
    for (const name of await readdir(dependency)) {
      if (/^(license|licence|notice|copyright)(\.|$)/i.test(name)) {
        await mkdir(target, {recursive:true});
        await cp(join(dependency, name), join(target, name), {recursive:true});
      }
    }
  }
  await cp('Excalidraw-LICENSE.txt', join(out, 'Excalidraw-LICENSE.txt'));
  await mkdir('../annotator/vendor', {recursive:true});
  execFileSync('python3', ['-c', `
from pathlib import Path
from sys import argv
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
root = Path(argv[1])
with ZipFile('../annotator/vendor/excalidraw.zip', 'w') as archive:
    for path in sorted(root.rglob('*')):
        if path.is_file():
            archive.writestr(ZipInfo(path.relative_to(root).as_posix()), path.read_bytes(), ZIP_DEFLATED)
`, out]);
} finally {
  await rm(out, {recursive:true, force:true});
}

"""Generate the release manifest from a fresh, checksum-verified upstream extraction."""

import argparse
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.geometry.native_runtime import MANIFEST, build_manifest, extract_verified_archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    workdir = Path('build').resolve()
    workdir.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='freecad-manifest-', dir=workdir) as directory:
        root = extract_verified_archive(args.archive.resolve(), Path(directory))
        output = build_manifest(root)
        with MANIFEST.open('wb') as stream, gzip.GzipFile(fileobj=stream, mode='wb', filename='', mtime=0) as zipped:
            zipped.write(json.dumps(output, sort_keys=True, separators=(',', ':')).encode())
    print(f'Generated pinned manifest for {len(output["entries"])} FreeCAD entries.')


if __name__ == '__main__':
    main()

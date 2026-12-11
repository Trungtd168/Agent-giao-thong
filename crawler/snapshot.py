"""Import local source PDFs into a content-addressed snapshot directory."""
import argparse
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def import_pdf(source: Path, archive: Path) -> Path:
    archive.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    temporary = None
    try:
        with source.open("rb") as reader, NamedTemporaryFile(dir=archive, delete=False) as staging:
            temporary = Path(staging.name)
            while block := reader.read(1024 * 1024):
                digest.update(block)
                staging.write(block)
            staging.flush()
            os.fsync(staging.fileno())
            target = archive / (digest.hexdigest() + ".pdf")
            try:
                target.hardlink_to(temporary)
            except FileExistsError:
                # A corrupt existing blob must not masquerade as this digest.
                existing = hashlib.sha256()
                with target.open("rb") as cached:
                    while block := cached.read(1024 * 1024):
                        existing.update(block)
                if existing.hexdigest() != digest.hexdigest():
                    os.replace(temporary, target)
            return target
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    for source in args.sources:
        print(source, import_pdf(source, args.archive), sep="\t")

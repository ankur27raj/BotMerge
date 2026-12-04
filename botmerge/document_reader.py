"""Restricted subprocess for extracting text from small synthetic owner documents."""

import io
import json
import resource
import sys
import zipfile
from pathlib import PurePath


def extract(name, raw):
    suffix = PurePath(name).suffix.lower()
    if suffix == ".txt":
        return raw.decode("utf-8-sig")
    if suffix == ".docx":
        from defusedxml import ElementTree

        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > 128 or sum(f.file_size for f in entries) > 4_000_000:
                raise ValueError("Oversize document archive")
            root = ElementTree.fromstring(archive.read("word/document.xml"))
            return "\n".join(
                "".join(t.text or "" for t in p.findall(".//{*}t")) for p in root.findall(".//{*}p")
            )
    from pypdf import PdfReader, overwrite_configuration

    overwrite_configuration(
        zlib_maximum_output_length=4_000_000,
        lzw_maximum_output_length=4_000_000,
        stream_decoding_work_maximum_length=12_000_000,
        maximum_declared_stream_length=4_000_000,
    )

    pdf = PdfReader(io.BytesIO(raw), strict=True)
    if pdf.is_encrypted or len(pdf.pages) > 25:
        raise ValueError("Unsupported PDF")
    return "\n".join(p.extract_text() or "" for p in pdf.pages)


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    # Linux supports address-space limits. The format and CPU limits apply on macOS too.
    limit = 384 * 1024 * 1024
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    raw = sys.stdin.buffer.read(524289)
    if len(raw) > 524288:
        raise ValueError("Oversize document")
    print(json.dumps(extract(sys.argv[1], raw)[:80000]))


if __name__ == "__main__":
    main()

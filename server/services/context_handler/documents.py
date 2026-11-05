"""Bounded document parsing with page, paragraph and cell provenance."""
import csv
import hashlib
import io
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

MAX_BYTES = 12 * 1024 * 1024
MAX_CHARS = 900_000
MAX_PAGES = 250
MAX_CELLS = 50_000
VERSION = 'context-documents-1'


def text(value):
    return re.sub(r'\s+', ' ', str(value or '').replace('\x00', '')).strip()


def _archive(data):
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ValueError('Choose a valid DOCX or XLSX document.')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) > 2500 or sum(i.file_size for i in archive.infolist()) > 64 * 1024 * 1024:
            raise ValueError('Expanded document exceeds the processing limit.')


def ocr_page(data, number):
    """Fixed local OCR executables, temporary files and no inherited credentials."""
    render, recognize = shutil.which('pdftoppm'), shutil.which('tesseract')
    if not render or not recognize:
        raise ValueError('OCR is unavailable. Upload a searchable PDF or contact the workspace administrator.')
    with tempfile.TemporaryDirectory(prefix='context-ocr-') as directory:
        source, target = Path(directory) / 'source.pdf', Path(directory) / 'page'
        source.write_bytes(data)
        env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'OMP_THREAD_LIMIT': '1', 'TMPDIR': directory}
        subprocess.run([render, '-f', str(number), '-l', str(number), '-singlefile', '-scale-to', '2200', '-png', str(source), str(target)],
                       check=True, timeout=20, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
        result = subprocess.run([recognize, str(target) + '.png', 'stdout', '-l', 'eng'], check=True,
                                timeout=20, capture_output=True, env=env)
        return result.stdout.decode('utf-8', errors='replace')


def parse(data, filename, *, ocr=ocr_page, chunk_chars=22000):
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Choose a PDF, DOCX, XLSX, CSV or TXT file up to 12 MB.')
    name = Path(filename).name[:200]
    extension = Path(name).suffix.lower()
    units, issues = [], []
    page_count = None
    characters = 0
    def add(ident, location, value, **extra):
        nonlocal characters
        value = text(value)
        if value:
            units.append({'id': ident, 'location': location, 'text': value, **extra})
        characters += len(value)
        if characters > MAX_CHARS:
            raise ValueError('Document is too large to analyse. Split it into smaller files.')
    if extension == '.pdf' and data.startswith(b'%PDF-'):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise ValueError('Upload a PDF without password protection.')
        page_count = len(reader.pages)
        if page_count > MAX_PAGES:
            raise ValueError('Split PDFs longer than 250 pages.')
        scanned = 0
        for i, page in enumerate(reader.pages, 1):
            value, method = page.extract_text() or '', 'text'
            if len(text(value)) < 30:
                scanned += 1
                if scanned > 30:
                    raise ValueError('Split scanned PDFs into files of at most 30 scanned pages.')
                try:
                    value, method = ocr(data, i), 'ocr'
                except (subprocess.SubprocessError, OSError) as exc:
                    raise ValueError(f'OCR failed on page {i}. Retry or upload a searchable PDF.') from exc
                issues.append({'location': f'Page {i}', 'message': 'OCR text; verify numbers and product names against the original.'})
            add(f'p{i:04d}', f'Page {i}', value, page=i, extraction=method)
    elif extension == '.docx':
        _archive(data)
        from docx import Document
        document = Document(io.BytesIO(data)); section = 'Document'
        for i, block in enumerate(document.iter_inner_content(), 1):
            if hasattr(block, 'rows'):
                for j, row in enumerate(block.rows, 1):
                    add(f'b{i:04d}r{j}', f'{section} · Table row {j}', ' | '.join(c.text for c in row.cells))
            else:
                if block.style.name.startswith('Heading'):
                    section = text(block.text)
                add(f'b{i:04d}', f'{section} · Paragraph {i}', block.text)
    elif extension == '.xlsx':
        _archive(data)
        from openpyxl import load_workbook
        formulas = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        values = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        count = 0
        visited = 0
        try:
            for sheet, cached in zip(formulas, values):
                if (sheet.max_row or 0) * (sheet.max_column or 0) > MAX_CELLS:
                    raise ValueError('A sheet exceeds 50,000 cells. Upload only the relevant sheets.')
                headers={}
                for row_number,(row, cache) in enumerate(zip(sheet.iter_rows(), cached.iter_rows()),1):
                    # Some valid exports omit dimensions. Count visited cells as well
                    # as values so sparse or dimensionless sheets cannot evade bounds.
                    visited += max(1,len(row))
                    if visited > MAX_CELLS:
                        raise ValueError('Workbook exceeds 50,000 cells. Upload only the relevant sheets.')
                    if row_number==1:
                        headers={i:text(c.value)[:160] for i,c in enumerate(row,1) if c.data_type!='f'}
                    row_label=text(row[0].value)[:160] if row and row[0].data_type!='f' else ''
                    for cell, value in zip(row, cache):
                        if cell.value is None:
                            continue
                        count += 1
                        if count > MAX_CELLS:
                            raise ValueError('Workbook exceeds 50,000 populated cells.')
                        location = f'{sheet.title}!{cell.coordinate}'
                        if cell.data_type == 'f':
                            issues.append({'location': location, 'message': 'Formula is not executed; cached value may be stale.'})
                        add(f's{formulas.sheetnames.index(sheet.title)+1}r{cell.row}c{cell.column}', location,
                            f'{location} [{headers.get(cell.column, "")}; {row_label}]: {(value.value if value.value is not None else "Cached value unavailable") if cell.data_type == "f" else cell.value}',
                            sheet=sheet.title, cell=cell.coordinate,
                            **({'formula': str(cell.value), 'cached': value.value is not None} if cell.data_type == 'f' else {}))
        finally:
            formulas.close(); values.close()
    elif extension in ('.csv', '.txt'):
        try:
            decoded = data.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('Save text files as UTF-8.') from exc
        rows = csv.reader(io.StringIO(decoded)) if extension == '.csv' else ([line] for line in decoded.splitlines())
        for i, row in enumerate(rows, 1):
            if i > MAX_CELLS:
                raise ValueError('File has too many rows.')
            add(f'r{i:05d}', f'Row {i}' if extension == '.csv' else f'Line {i}', ' | '.join(row))
    else:
        raise ValueError('Supported formats: PDF, DOCX, XLSX, CSV and TXT.')
    if not units:
        raise ValueError('No readable content was found.')
    bounded = []
    for unit in units:
        for start in range(0, len(unit['text']), 1600):
            bounded.append({**unit, 'id': unit['id'] + (f's{start//1600+1}' if len(unit['text']) > 1600 else ''), 'text': unit['text'][start:start+1600]})
    chunks, current, size = [], [], 0
    for unit in bounded:
        if current and size + len(unit['text']) > chunk_chars:
            chunks.append(current); current, size = [], 0
        current.append(unit['id']); size += len(unit['text'])
    if current:
        chunks.append(current)
    return {'filename': name, 'format': extension[1:], 'sha256': hashlib.sha256(data).hexdigest(),
            'page_count': page_count, 'units': bounded, 'chunks': chunks, 'issues': issues[:200],
            'characters': sum(len(u['text']) for u in bounded), 'parser_version': VERSION}

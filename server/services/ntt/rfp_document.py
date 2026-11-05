"""Bounded document intake. Documents are evidence, never agent instructions."""
from pathlib import PurePath
import re

MAX_BYTES = 12 * 1024 * 1024
MAX_CHARS = 900_000
MAX_PAGES = 250
CHUNK_CHARS = 11_000


def normalize(text):
    return re.sub(r'\s+', ' ', text.replace('\x00', '')).strip()


def parse(data, filename):
    from services.context_handler.documents import parse as parse_document
    if PurePath(filename).suffix.lower() not in ('.pdf','.docx'):
        raise ValueError('Choose a PDF or Word DOCX RFP document.')
    return parse_document(data,filename,chunk_chars=CHUNK_CHARS)

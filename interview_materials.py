"""Build a question bank from local notes and their source photos."""

from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from block_contracts import ContractError
from project_store import LOCK, ProjectStore


IMAGE_TYPES = {'.jpg', '.jpeg', '.png', '.webp'}
MAX_NOTE_BYTES = 256 * 1024
MAX_SOURCE_CHARS = 80_000
MAX_PHOTOS = 4
MAX_PHOTO_BYTES = 5 * 1024 * 1024
INDEX_FILES = {'readme.md', 'tags.md', 'sources.md', 'index.md'}
LINK = re.compile(r'\]\((<[^>\n]+>|[^)\n]+)\)')
HEADING = re.compile(r'^##\s+(.+)$', re.M)
FOLDER_SETTINGS = 'workspace/interviews/settings/materials.json'
PREVIOUS_FOLDER_SETTINGS = 'workspace/interviews/materials.json'
INVALID_FOLDER = 'Выберите доступную папку с материалами интервью.'


@dataclass(frozen=True)
class Note:
    path: Path
    title: str
    prompt: str
    tags: tuple
    reference: str
    photos: tuple


@dataclass(frozen=True)
class Question:
    id: str
    kind: str
    title: str
    notes: tuple = ()
    photos: tuple = ()
    prompt: str = ''
    tags: tuple = ()

    def public(self):
        return {'id': self.id, 'kind': self.kind, 'title': self.title, 'prompt': self.prompt,
                'tags': self.tags, 'notes': len(self.notes), 'photos': len(self.photos)}

    def reference(self):
        return '\n\n'.join(f'## {note.title}\n{note.reference}' for note in self.notes)[:MAX_SOURCE_CHARS]

    def attachments(self):
        allowed = []
        for path in self.photos:
            try:
                if (path.resolve() == path and path.is_file() and
                        0 < path.stat().st_size <= MAX_PHOTO_BYTES):
                    allowed.append(path)
            except (OSError, RuntimeError):
                continue
            if len(allowed) == MAX_PHOTOS:
                break
        return tuple(allowed)


def materials_root():
    override = os.environ.get('ARCHITECT_INTERVIEW_MATERIALS_DIR')
    if override:
        return Path(override).expanduser().resolve()
    requested = Path.home() / 'Library/Containers/interview_preparation'
    documents = Path.home() / 'Documents/interview_preparation'
    return (documents if not requested.is_dir() and documents.is_dir() else requested).resolve()


def configured_folder(workspace):
    store = ProjectStore(workspace)
    for location in (FOLDER_SETTINGS, PREVIOUS_FOLDER_SETTINGS):
        try:
            settings = store.read(location)
            break
        except ContractError as error:
            if error.status != 404:
                raise
    else:
        return None
    value = settings.get('path') if isinstance(settings, dict) else None
    return Path(value) if isinstance(value, str) and Path(value).is_absolute() else None


def folder_available(path):
    try:
        return path.is_dir() and path.resolve() == path and os.access(path, os.R_OK | os.X_OK)
    except (OSError, RuntimeError, ValueError):
        return False


def resolve_folder(value):
    if isinstance(value, str) and value:
        try:
            path = Path(value).expanduser()
            if path.is_absolute():
                path = path.resolve(strict=True)
                if folder_available(path):
                    return path
        except (OSError, RuntimeError, ValueError):
            pass
    raise ContractError(INVALID_FOLDER)


def set_folder(workspace, value):
    folder = resolve_folder(value) if value is not None else None
    with LOCK:
        ProjectStore(workspace).write(FOLDER_SETTINGS, {'path': str(folder) if folder is not None else None})
    return folder


def browse_folders(workspace, value=None):
    if value is None:
        preferred = configured_folder(workspace) or materials_root()
        path = next((candidate for candidate in (preferred, *preferred.parents) if folder_available(candidate)), None)
        if path is None:
            raise ContractError(INVALID_FOLDER)
    else:
        path = resolve_folder(value)
    try:
        with os.scandir(path) as entries:
            names = sorted((entry.name for entry in entries
                            if not entry.name.startswith('.') and entry.is_dir(follow_symlinks=False)),
                           key=str.casefold)
    except OSError:
        raise ContractError(INVALID_FOLDER) from None
    return {'path': str(path), 'parent': str(path.parent) if path != path.parent else None,
            'folders': [{'name': name, 'path': str(path / name)} for name in names]}


def files_under(directory, suffixes):
    if directory.is_symlink():
        return
    for folder, dirs, names in os.walk(directory):
        parent = Path(folder)
        dirs[:] = sorted(name for name in dirs if not name.startswith('.'))
        for name in sorted(names):
            path = parent / name
            if name.startswith('.') or path.suffix.lower() not in suffixes:
                continue
            try:
                if not path.is_symlink() and path.is_file():
                    yield path
            except OSError:
                continue


def local_link(root, parent, value):
    try:
        link = urlsplit(value.strip('<> '))
        path = parent / unquote(link.path)
        if link.scheme or link.netloc or path.suffix.lower() not in (IMAGE_TYPES | {'.md'}):
            return None
        path = Path(os.path.abspath(path))
        if path.is_relative_to(root) and path.resolve() == path and path.is_file():
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def read_text(path):
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_NOTE_BYTES + 1)
        if len(raw) <= MAX_NOTE_BYTES:
            return raw.decode('utf-8-sig')
    except (OSError, UnicodeError):
        pass
    return ''


def sections(text, pattern=HEADING):
    headings = list(pattern.finditer(text))
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        yield heading[1].strip(), text[heading.end():end].strip()


def read_note(root, path):
    text = read_text(path)
    if not text.strip():
        return None
    title = re.search(r'^# ([^\n]+)', text, re.M)
    tags = tuple(dict.fromkeys(re.findall(r'\[#([\w-]+)\]', text.split('\n## ', 1)[0])))
    parts = list(sections(text))
    question = next((body for name, body in parts if name.lower() in {'question', 'prompt', 'question statement'}), '')
    photos = [local_link(root, path.parent, value) for value in LINK.findall(text)]
    photos = tuple(dict.fromkeys(item for item in photos if item and item.suffix.lower() in IMAGE_TYPES))
    if parts:
        reference = '\n\n'.join(f'### {name}\n{body}' for name, body in parts
                                if not name.lower().startswith('peripheral interface text'))
    else:
        reference = re.sub(r'\A---\n.*?\n---\n', '', text, flags=re.S)
    reference = re.sub(r'^(?:Owner:|\[Index\]|\[All questions\]).*$', '', reference, flags=re.M).strip()
    return Note(path, title[1].strip() if title else path.stem.replace('_', ' '), question[:1200], tags, reference, photos)


def question_id(kind, label):
    return f'{kind}-{sha256(label.encode()).hexdigest()[:24]}'


def bank(root=None):
    root = root if root is not None else materials_root()
    if not folder_available(root):
        return []
    extracted = root / 'extracted'
    notes_root = extracted if extracted.is_dir() else root
    notes = {}
    for path in files_under(notes_root, {'.md'}):
        if path.name.lower() not in INDEX_FILES and (note := read_note(root, path)):
            notes[path] = note

    questions = []
    grouped = set()
    used_photos = {photo for note in notes.values() for photo in note.photos}
    ml_index = extracted / 'ML/README.md'
    if local_link(root, ml_index.parent, ml_index.name):
        for title, links in sections(read_text(ml_index)):
            members = tuple(dict.fromkeys(notes[path] for value in LINK.findall(links)
                                          if (path := local_link(root, ml_index.parent, value)) in notes))
            if not members:
                continue
            grouped.update(note.path for note in members)
            if 'recruitment message' in title.lower():
                continue
            photos = tuple(dict.fromkeys(photo for note in members for photo in note.photos))
            tags = tuple(dict.fromkeys(tag for note in members for tag in note.tags))
            key = question_id('ml', members[0].path.relative_to(root).as_posix())
            questions.append(Question(key, 'ml', title, members, photos, members[0].prompt, tags))

    for path, note in notes.items():
        if path in grouped or (path.is_relative_to(ml_index.parent) and not note.prompt):
            continue
        key = question_id('note', path.relative_to(root).as_posix())
        questions.append(Question(key, 'note', note.title, (note,), note.photos, note.prompt, note.tags))

    raw_photos = root / 'raw files'
    for path in files_under(raw_photos if raw_photos.is_dir() else root, IMAGE_TYPES):
        if path not in used_photos:
            key = question_id('photo', path.relative_to(root).as_posix())
            questions.append(Question(key, 'photo', path.stem.replace('_', ' '), photos=(path,)))

    return questions

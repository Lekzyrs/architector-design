"""Local HTTP entry point for the four design stages."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import webbrowser
from zipfile import ZipFile
import task_boards

import codex_chat
import design_documents
import interview_sessions
from localization import language, translate
import metric_trees
import mock_interview
import problem_spaces
import solution_spaces
from block_contracts import ContractError
from local_workspace import Community, LOCAL_USER

WEB = Path(__file__).resolve().parent / 'annotator'
TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css'}
ASSETS = {'/' + p.relative_to(WEB).as_posix(): p for p in WEB.rglob('*') if p.suffix in TYPES}
ASSETS['/'] = WEB / 'home.html'
# Bookmarks from before the workspace home used the root path for documents.
DESIGN_PARAMS = {'view', 'project', 'id', 'doc', 'release', 'new', 'tree', 'metric', 'mode'}
# Board saves send new pictures in parts of up to 8 MB, a document figure is one PNG.
MAX_BODY = 32 * 1024 * 1024
ROUTES = {'design-documents': design_documents, 'problem-spaces': problem_spaces,
          'task-boards': task_boards, 'solution-spaces': solution_spaces, 'metric-trees': metric_trees,
          'mock-interview': mock_interview, 'interview-sessions': interview_sessions}


class Handler(BaseHTTPRequestHandler):
    def local(self):
        host = self.headers.get('Host')
        if host not in {f'{name}:{self.server.server_port}' for name in ('127.0.0.1', 'localhost')}:
            raise ContractError('Недопустимый адрес сервера.', 403)
        if self.headers.get('Origin') not in (None, 'http://' + host):
            raise ContractError('Запрос разрешён только из этого приложения.', 403)

    def send(self, body, mime, status=200, cache='no-store', etag=None):
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Cache-Control', cache)
        if etag:
            self.send_header('ETag', etag)
        self.end_headers()
        self.wfile.write(body)

    def static(self, etag, read, mime):
        # The browser keeps app files and asks before each use, so an updated app shows up at once.
        if etag in (tag.strip() for tag in self.headers.get('If-None-Match', '').split(',')):
            self.send_response(304)
            self.send_header('ETag', etag)
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            return
        self.send(read(), mime, cache='no-cache', etag=etag)

    def json(self, value, status=200):
        self.send(json.dumps(value, ensure_ascii=False).encode(), 'application/json', status)

    def do_GET(self):
        try:
            self.local()
            url = urlsplit(self.path)
            path = url.path
            if path == '/' and DESIGN_PARAMS.intersection(parse_qs(url.query, keep_blank_values=True)):
                path = '/design-docs.html'
            if path.startswith('/board-sdk/'):
                name = path.removeprefix('/board-sdk/')
                mime = {**TYPES, '.woff2':'font/woff2', '.txt':'text/plain'}.get(Path(name).suffix)
                if mime:
                    with ZipFile(WEB / 'vendor/excalidraw.zip') as bundle:
                        try:
                            info = bundle.getinfo(name)
                        except KeyError:
                            raise ContractError('Страница не найдена.', 404) from None
                        self.static(f'"{info.CRC:08x}-{info.file_size:x}"', lambda: bundle.read(info), mime)
                    return
            asset = ASSETS.get(path)
            if asset is None:
                raise ContractError('Страница не найдена.', 404)
            stat = asset.stat()
            self.static(f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"', asset.read_bytes, TYPES[asset.suffix])
        except ContractError as exc:
            self.json({'error': translate(str(exc))}, exc.status)

    def do_POST(self):
        token = language.set('en' if self.headers.get('X-Architect-Language') == 'en' else 'ru')
        try:
            self.handle_api_request()
        finally:
            language.reset(token)

    def handle_api_request(self):
        try:
            self.local()
            if (self.headers.get('X-Architect-Request') != '1' or self.headers.get_content_type() != 'application/json'
                    or self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin', 'none')):
                raise ContractError('Ожидается запрос из приложения.', 403)
            if self.headers.get('Transfer-Encoding'):
                raise ContractError('Неподдерживаемый формат запроса.')
            size = int(self.headers.get('Content-Length', 0))
            if size <= 0:
                raise ContractError('Пустой запрос.')
            if size > MAX_BODY:
                raise ContractError('Запрос слишком большой.', 413)
            self.connection.settimeout(100)
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ContractError('Ожидается JSON-объект.')
            parts = urlsplit(self.path).path.strip('/').split('/')
            if len(parts) != 3 or parts[0] != 'api':
                raise ContractError('Маршрут не найден.', 404)
            _, resource, action = parts
            if resource == 'community' and action == 'session':
                result = {'enabled': False, 'local': True, 'user': {**LOCAL_USER, 'username': translate(LOCAL_USER['username'])}, 'registration_open': False}
            elif resource == 'codex':
                result = codex_chat.request(Community().root, LOCAL_USER, body, action)
            elif resource in ROUTES:
                result = ROUTES[resource].request(Community(), LOCAL_USER, body, action)
            else:
                raise ContractError('Маршрут не найден.', 404)
            self.json(result)
        except ContractError as exc:
            self.json({'error': translate(str(exc))}, exc.status)
        except (ValueError, UnicodeError):
            self.json({'error': translate('Некорректный формат запроса.')}, 400)


class Server(ThreadingHTTPServer):
    # Before Python 3.15 the server waits for at most 5 connections. A page opens more at once,
    # macOS resets the extra ones, and the page stays blank without the script it lost.
    request_queue_size = 128


def main(open_browser=False):
    parser = argparse.ArgumentParser(description='Запустить Архитектор Дизайн')
    parser.add_argument('--port', type=int, default=8771)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    with Server(('127.0.0.1', args.port), Handler) as server:
        origin = f'http://127.0.0.1:{server.server_port}'
        print('Архитектор Дизайн — ' + origin, flush=True)
        if open_browser and not args.no_browser:
            webbrowser.open(origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()

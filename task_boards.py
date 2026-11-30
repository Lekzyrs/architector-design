"""Task-owned Excalidraw scenes and immutable PNG snapshots for document sections."""
import base64
import binascii
import json
import time
import uuid

from block_contracts import ContractError
from design_documents import SECTIONS, identity
from task_context import task_record


def task_title(db, owner, body):
    title, links, _ = task_record(db, owner, body)
    if title:
        return title
    for key, table in [('tree_id', 'problem_spaces'), ('metric_tree_id', 'metric_trees')]:
        if links.get(key):
            row = db.execute(f'SELECT title FROM {table} WHERE owner=? AND id=?', (owner, links[key])).fetchone()
            if row:
                return row['title']
    raise ContractError('Задача не найдена.', 404)


def remove(db, owner, task_id):
    for table in ('task_boards', 'board_figures'):
        db.execute(f'DELETE FROM {table} WHERE owner=? AND task_id=?', (owner, task_id))


def copy(db, owner, original, dest):
    db.execute('''INSERT INTO task_boards SELECT owner, ?, revision, scene FROM task_boards
                  WHERE owner=? AND task_id=?''', (dest, owner, original))
    db.execute('''INSERT INTO board_figures SELECT owner, ?, id, section, png FROM board_figures
                  WHERE owner=? AND task_id=? ORDER BY rowid''', (dest, owner, original))


def request(hub, user, body, action):
    task = identity(body.get('task_id'))
    owner = user['id']
    key = (owner, task)
    with hub.db() as db:
        db.execute('BEGIN' if action in ('get', 'figures') else 'BEGIN IMMEDIATE')
        if action == 'figures':
            return {'figures': [dict(id=r['id'], section=r['section'], image='data:image/png;base64,' +
                                base64.b64encode(r['png']).decode('ascii')) for r in db.execute(
                'SELECT id, section, png FROM board_figures WHERE owner=? AND task_id=? ORDER BY rowid', key)]}
        title = task_title(db, owner, body)
        if action == 'get':
            row = db.execute('SELECT revision, scene FROM task_boards WHERE owner=? AND task_id=?', key).fetchone()
            return {'title': title, 'revision': row['revision'] if row else 0,
                    'scene': json.loads(row['scene']) if row else None}
        if action == 'save':
            scene, version = body.get('scene'), body.get('revision')
            if (type(version) is not int or version < 0 or not isinstance(scene, dict)
                    or scene.get('type') != 'excalidraw' or not isinstance(scene.get('elements'), list)
                    or not isinstance(scene.get('files', {}), dict) or not isinstance(scene.get('appState', {}), dict)):
                raise ContractError('Некорректная сцена Excalidraw.')
            content = json.dumps(scene, ensure_ascii=False, separators=(',', ':'))
            row = db.execute('SELECT revision,scene FROM task_boards WHERE owner=? AND task_id=?', key).fetchone()
            if row and row['scene'] == content:
                return {'revision': row['revision']}
            if version != (row['revision'] if row else 0):
                raise ContractError('Доска изменилась в другой вкладке. Скачайте свою версию и обновите страницу.', 409)
            db.execute('INSERT OR REPLACE INTO task_boards VALUES(?,?,?,?)', (*key, version + 1, content))
            return {'revision': version + 1}
        if action == 'question':
            from problem_spaces import bind_tree, problem_tree
            from task_context import used_by_other_task
            _, links, sections = task_record(db, owner, body)
            tree_id = links.get('tree_id') or str(uuid.uuid4())
            if used_by_other_task(db, owner, task, 'tree_id', tree_id):
                raise ContractError('Сначала отделите общее дерево в списке задач.', 409)
            items = body.get('questions', [body])
            if not isinstance(items, list) or not items or not all(isinstance(item, dict) for item in items):
                raise ContractError('Выберите вопросы для переноса.')
            questions = problem_tree([{'question': item.get('question'), 'answer': item.get('answer', ''),
                                       'children': []} for item in items])
            row = db.execute('SELECT tree FROM problem_spaces WHERE owner=? AND id=?', (owner, tree_id)).fetchone()
            nodes = json.loads(row['tree']) if row else []
            pairs = {(node['question'], node['answer']) for node in nodes}
            titles = {node['question'] for node in nodes}
            added = 0
            for question in questions:
                pair = (question['question'], question['answer'])
                if pair in pairs or ('questions' in body and not pair[1] and pair[0] in titles):
                    continue
                nodes.append(question)
                pairs.add(pair)
                titles.add(pair[0])
                added += 1
            if added:
                encoded = json.dumps(nodes, ensure_ascii=False)
                db.execute("""INSERT INTO problem_spaces(id,owner,title,problem,tree,revision,updated)
                              VALUES(?,?,?,'',?,1,?) ON CONFLICT(id) DO UPDATE SET
                              tree=excluded.tree,revision=problem_spaces.revision+1,updated=excluded.updated""",
                           (tree_id, owner, title, encoded, time.time()))
            if not links.get('tree_id'):
                bind_tree(db, user, {'doc':task} if sections else
                          {'draft_task':task, 'companion':links.get('metric_tree_id')}, tree_id, False)
            return {'tree_id': tree_id, 'added': added}
        if action not in ('add-figure', 'remove-figure'):
            raise ContractError('Маршрут не найден.', 404)
        figure = identity(body.get('id'))
        if action == 'remove-figure':
            db.execute('DELETE FROM board_figures WHERE owner=? AND task_id=? AND id=?', (*key, figure))
            return {}
        if action == 'add-figure':
            section, image = body.get('section'), body.get('image')
            if section not in SECTIONS or not isinstance(image, str) or not image.startswith('data:image/png;base64,'):
                raise ContractError('Выберите фрагмент и раздел документа.')
            try:
                png = base64.b64decode(image.partition(',')[2], validate=True)
            except (ValueError, binascii.Error):
                png = b''
            if not png.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ContractError('Выберите фрагмент и раздел документа.')
            db.execute('INSERT OR IGNORE INTO board_figures VALUES(?,?,?,?,?)', (*key, figure, section, png))
            return {'id': figure}
        raise ContractError('Маршрут не найден.', 404)

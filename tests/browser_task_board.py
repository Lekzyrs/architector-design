"""Offline board smoke test with a real canvas, native scene download and PDF image."""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
import serve
from design_server import DesignServer


def main():
    with patch.object(serve.Handler, 'log_message', lambda *args: None), DesignServer() as server, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'))
        context = browser.new_context(locale='ru-RU', viewport={'width': 1280, 'height': 800})
        external = []
        def offline(route):
            if urlsplit(route.request.url).hostname not in (None, '127.0.0.1'):
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()
        context.route('**/*', offline)
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(server.origin)
        page.locator('.product[href="/design-docs.html"]').click()
        page.locator('#create').click()
        page.locator('#task-name').fill('Интервью')
        page.locator('#submit-task').click()
        page.locator('#open-task-board').click()
        expect(page.locator('#board-title')).to_have_text('Интервью')
        canvas = page.locator('.excalidraw__canvas.interactive')
        expect(canvas).to_be_visible()
        # On a phone the stage links sit in the ⋯ menu, and the header stays short.
        page.set_viewport_size({'width': 390, 'height': 844})
        problems = page.get_by_role('link', name='Дерево проблем', exact=True)
        expect(problems).to_be_hidden()
        assert page.locator('.board-header').bounding_box()['height'] <= 120, page.locator('.board-header').bounding_box()
        page.locator('#board-menu summary').click()
        expect(problems).to_be_visible()
        page.locator('#board-menu summary').click()
        page.set_viewport_size({'width': 1280, 'height': 800})
        expect(problems).to_be_visible()
        page.get_by_role('link', name='Дерево проблем', exact=True).click()
        expect(page.locator('#add-root')).to_be_visible()
        page.locator('#add-root').click()
        page.locator('#question-editor textarea').first.fill('Первый вопрос')
        page.locator('#save').click()
        expect(page.locator('#status')).to_have_text('Сохранено')
        page.locator('#open-task-board').click()
        expect(canvas).to_be_visible()
        canvas.click(position={'x':300,'y':225})
        page.locator('label').filter(has=page.locator('[data-testid=toolbar-rectangle]')).click()
        page.mouse.move(400, 300)
        page.mouse.down()
        page.mouse.move(570, 420, steps=8)
        page.mouse.up()
        page.keyboard.press('v')
        page.mouse.click(410, 300)
        page.keyboard.press('ControlOrMeta+a')
        expect(page.locator('#fragment')).to_be_enabled()
        page.locator('#fragment').click()
        page.locator('#section').select_option('validation')
        page.locator('#apply').click()
        expect(page.locator('#feedback')).to_contain_text('добавлен')
        page.get_by_role('link', name='Показать в документе').click()
        figure = page.locator('#doc-section-validation .board-figure')
        expect(figure).to_be_focused()
        expect(figure.locator('img')).to_be_in_viewport()
        expect(page.locator('#title')).to_have_value('Интервью')
        page.locator('#save').click()
        expect(page.locator('#save-status')).to_have_text('Все изменения сохранены')
        page.locator('#open-task-board').click()
        page.get_by_role('link', name='Дизайн-документ', exact=True).click()
        expect(page.locator('#title')).to_have_value('Интервью')
        expect(figure.locator('img')).to_be_visible()
        page.locator('#open-task-board').click()
        expect(canvas).to_be_visible()
        page.locator('label').filter(has=page.locator('[data-testid=toolbar-text]')).click()
        page.mouse.click(650, 340)
        page.locator('textarea.excalidraw-wysiwyg').fill('Как проверим результат?')
        page.keyboard.press('Escape')
        page.keyboard.press('v')
        page.mouse.click(670, 348)
        expect(page.locator('#question')).to_be_enabled()
        page.locator('#question').click()
        page.locator('#answer').fill('На отдельной неделе.')
        page.locator('#apply').click()
        page.get_by_role('link', name='Открыть вопрос', exact=True).click()
        inspector = page.locator('#question-editor')
        expect(inspector.get_by_label('Вопрос', exact=True)).to_have_value('Как проверим результат?')
        expect(inspector.get_by_label('Ответ', exact=True)).to_have_value('На отдельной неделе.')
        page.locator('#open-task-board').click()
        expect(canvas).to_be_visible()
        page.locator('.zoom-out-button').click()
        zoom = page.locator('.reset-zoom-button')
        expect(zoom).to_have_text('90%')
        page.reload()
        expect(canvas).to_be_visible()
        # The board opens at the zoom and position it was left at.
        expect(zoom).to_have_text('90%')
        with page.expect_download() as file:
            page.locator('#board-menu summary').click()
            page.locator('#download').click()
        scene = json.loads(Path(file.value.path()).read_text())
        assert any(el['type'] == 'rectangle' for el in scene['elements'])
        assert any(el.get('text') == 'Как проверим результат?' for el in scene['elements'])
        page.locator('#tasks').click()
        row = page.locator('.task-row').filter(has_text='Интервью')
        expect(row).to_contain_text('1/2')
        row.locator('.task-step').nth(3).click()
        expect(page.locator('#doc-section-validation .board-figure img')).to_be_visible()
        with page.expect_download() as file:
            page.locator('#download-pdf').click()
        assert any(sheet.images for sheet in PdfReader(file.value.path()).pages)
        page.locator('.board-figure button').click()
        expect(page.locator('.board-figure')).to_have_count(0)
        # A native scene can be dropped onto another, initially empty task board.
        page.locator('#back-list').click()
        page.locator('#create').click()
        page.locator('#task-name').fill('Second board')
        page.locator('#submit-task').click()
        page.locator('#open-task-board').click()
        expect(canvas).to_be_visible()
        with page.expect_download() as file:
            page.locator('#board-menu summary').click()
            page.locator('#download').click()
        assert not json.loads(Path(file.value.path()).read_text())['elements']
        # The dropped scene has a picture. It is saved once, later changes do not send it again.
        picture = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
        scene['files'] = {'picture': {'id': 'picture', 'mimeType': 'image/png', 'dataURL': picture, 'created': 1}}
        shape = next(el for el in scene['elements'] if el['type'] == 'rectangle')
        scene['elements'].append({**shape, 'id': 'picture-element', 'type': 'image', 'fileId': 'picture', 'status': 'saved',
                                  'scale': [1, 1], 'x': shape['x'] + 400, 'boundElements': []})
        canvas.evaluate("""(canvas, scene) => {
            const transfer = new DataTransfer();
            transfer.items.add(new File([JSON.stringify(scene)], 'interview.excalidraw',
                {type:'application/vnd.excalidraw+json'}));
            canvas.dispatchEvent(new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer:transfer}));
        }""", scene)
        expect(page.locator('#board-status')).to_have_text('Сохранено')
        page.reload()
        expect(canvas).to_be_visible()
        with page.expect_download() as file:
            page.locator('#board-menu summary').click()
            page.locator('#download').click()
        imported = json.loads(Path(file.value.path()).read_text())
        assert {el['id'] for el in scene['elements']} == {el['id'] for el in imported['elements']}
        assert imported['files']['picture']['dataURL'] == picture
        with page.expect_response(lambda r: r.url.endswith('/api/task-boards/save')) as saved:
            canvas.click(position={'x': 1120, 'y': 600})
            page.keyboard.press('ControlOrMeta+a')
            page.keyboard.press('ArrowDown')
        body = saved.value.request.post_data
        assert '"picture-element"' in body and 'dataURL' not in body, body[:300]
        page.keyboard.press('Escape')
        for x, y, text in [(350, 220, 'Когда начнём?'), (350, 490, 'Подпись к схеме')]:
            page.locator('label').filter(has=page.locator('[data-testid=toolbar-text]')).click()
            page.mouse.click(x, y)
            page.locator('textarea.excalidraw-wysiwyg').fill(text)
            page.keyboard.press('Escape')
        page.keyboard.press('v')
        canvas.click(position={'x': 1120, 'y': 600})
        page.keyboard.press('ControlOrMeta+a')
        page.get_by_role('button', name='Добавить вопросы (3)', exact=True).click()
        expect(page.locator('#batch-list input')).to_have_count(3)
        page.locator('#cancel').click()
        canvas.click(position={'x': 1120, 'y': 600})
        page.get_by_role('button', name='Выбрать надписи', exact=True).click()
        checks = page.locator('#batch-list input')
        expect(checks).to_have_count(3)
        for check in checks.all():
            check.uncheck()
        expect(page.locator('#apply')).to_be_disabled()
        page.get_by_label('Как проверим результат?', exact=True).check()
        page.get_by_label('Когда начнём?', exact=True).check()
        page.locator('#apply').click()
        expect(page.locator('#feedback')).to_contain_text('Добавлено вопросов: 2.')
        page.get_by_role('link', name='Открыть дерево', exact=True).click()
        for text in ('Как проверим результат?', 'Когда начнём?'):
            expect(page.get_by_role('button', name=text, exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='Подпись к схеме', exact=True)).to_have_count(0)
        # Text keeps its lines in the chosen section, and the link opens that section in the editor.
        page.goto(server.origin)
        page.locator('.product[href="/design-docs.html"]').click()
        page.locator('#create').click()
        page.locator('#task-name').fill('Текст в документ')
        page.locator('#submit-task').click()
        page.locator('#open-task-board').click()
        expect(canvas).to_be_visible()
        page.locator('label').filter(has=page.locator('[data-testid=toolbar-text]')).click()
        page.mouse.click(650, 340)
        page.locator('textarea.excalidraw-wysiwyg').fill('ndcg\nmasked logloss')
        page.keyboard.press('Escape')
        page.keyboard.press('v')
        page.mouse.click(670, 348)
        page.locator('#fragment').click()
        expect(page.locator('#document-text')).to_have_value('ndcg\nmasked logloss')
        page.locator('#section').select_option('model_training')
        page.locator('#apply').click()
        page.get_by_role('link', name='Показать в документе').click()
        added = page.locator('#doc-section-model_training .toastui-editor-ww-container [contenteditable=true]')
        expect(added.locator('p')).to_have_text(['ndcg', 'masked logloss'])
        expect(added).to_be_focused()
        expect(added).to_be_in_viewport()
        assert not external, external
        assert not errors, errors
        browser.close()
    print('PASS board drawing, autosave, question, scene export and PDF snapshot')


if __name__ == '__main__':
    main()

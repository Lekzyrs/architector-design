"""Exercise dictation setup and local Mermaid rendering with a simulated interview model."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design_server import DesignServer
import serve


def model(root, instructions, payload, **kwargs):
    if payload['task'] == 'prepare':
        return dict(title='Feed', brief='Design a news feed.', case_requirements='Latency', interviewer_notes='Quality')
    assert payload['task'] == 'diagram'
    return {'mermaid': 'flowchart LR\n A[Пользователь] --> B[CatBoost] --> C[Топ-3 подписки]'}


def check_voice_setup(page, lang):
    page.fill('#interview-response', 'Draft')
    mic = page.locator('#interview-microphone')
    dialog = page.locator('#voice-setup')
    with patch('setup_voice.install', side_effect=[serve.ContractError('offline', 503),
                                                  {'available': True, 'max_seconds': 300}]) as install:
        mic.click()
        expect(dialog).to_be_visible()
        expect(page.locator('#voice-install')).to_have_text('Install' if lang == 'en' else 'Установить')
        page.click('#voice-cancel')
        install.assert_not_called()
        mic.click()
        page.click('#voice-install')
        expect(page.locator('#interview-voice-status')).to_have_text('offline')
        mic.click()
        page.click('#voice-install')
        expect(page.locator('#interview-voice-status')).to_contain_text('Ready' if lang == 'en' else 'Готово')
        expect(mic).to_be_enabled()
        expect(page.locator('#interview-response')).to_have_value('Draft')
        assert install.call_count == 2


def main():
    with patch.object(serve.Handler, 'log_message', lambda *args: None), DesignServer() as server, \
            patch('interview_materials.bank', return_value=[]), patch('interview_sessions.call', side_effect=model), \
            sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('PLAYWRIGHT_CHROMIUM_EXECUTABLE'))
        for width, lang in [(1440, 'ru'), (390, 'en')]:
            page = browser.new_page(viewport={'width': width, 'height': 900})
            errors, external = [], []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('request', lambda r: external.append(r.url) if r.url.startswith(('http:', 'https:'))
                    and not r.url.startswith(server.origin + '/') else None)
            page.goto(f'{server.origin}/mock-interview.html?lang={lang}')
            page.locator('#interview-questions button').first.click()
            page.click('#interview-start')
            check_voice_setup(page, lang)
            page.click('#interview-diagram summary')
            page.click('#interview-diagram-generate')
            image = page.locator('#diagram-image')
            expect(image).to_be_visible(timeout=8000)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            for ext, button in [('png', '#diagram-png'), ('svg', '#diagram-svg'), ('md', '#interview-diagram-download')]:
                with page.expect_download() as event:
                    page.click(button)
                download = event.value
                assert download.suggested_filename.endswith('.' + ext)
                data = download.path().read_bytes()
                assert (data.startswith(b'\x89PNG') if ext == 'png' else b'CatBoost' in data)
            page.click('#diagram-expand')
            expect(page.locator('#diagram-full')).to_be_visible()
            expect(page.locator('#diagram-full #diagram-plus')).to_be_visible()
            for _ in range(4):
                page.click('#diagram-plus')
            box = image.bounding_box()
            assert box['width'] > width
            page.mouse.move(width / 2, box['y'] + box['height'] / 2)
            page.mouse.down()
            page.mouse.move(width / 2 + 34, box['y'] + box['height'] / 2)
            page.mouse.up()
            assert image.bounding_box()['x'] > box['x']
            page.click('#diagram-fit')
            page.keyboard.press('Escape')
            expect(page.locator('#diagram-full')).to_be_hidden()
            page.click('#diagram-edit')
            source = page.locator('#interview-diagram-source')
            source.fill('flowchart LR\n A --> [')
            expect(page.locator('#diagram-message.error')).to_be_visible()
            expect(page.locator('#diagram-png')).to_be_disabled()
            expect(page.locator('#interview-diagram-download')).to_be_enabled()
            source.fill('flowchart LR\n A --> B\n click B "https://example.org"')
            expect(page.locator('#diagram-message.error')).to_be_visible()
            source.fill('sequenceDiagram\n Alice->>Bob: Hello')
            expect(image).to_be_visible()
            page.reload()
            expect(image).to_be_visible()
            expect(source).to_be_hidden()
            assert not errors and not external, (errors, external)
            page.close()
            print(width, lang, 'PASS')
        browser.close()


if __name__ == '__main__':
    main()

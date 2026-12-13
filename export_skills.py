"""Export Architector methodologies as six portable Agent Skills."""
import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import design_assistant
import english_methods
import metric_trees
import problem_spaces
import solution_spaces
import tree_methods
from localization import language
from local_workspace import Community, LOCAL_USER


DEFAULTS = {
    'problems': problem_spaces.DEFAULT_METHOD,
    **solution_spaces.METHODS,
    'metrics': metric_trees.DEFAULT_METHOD,
    **design_assistant.METHODS,
}

# Description for discovery, then the workflow that is specific to Architector.
SKILLS = {
    'problems': ('problem-discovery',
                 ('Clarify an ML problem and record a problem tree with questions and answers.',
                  'Уточни постановку ML-задачи и собери дерево вопросов и ответов.'),
                 ('Draft questions whose answers would change a design decision. Preserve existing answers and leave unknowns open. To apply, use save_problem_tree with the current revision and retain untouched branches.',
                  'Предложи вопросы, ответы на которые изменят проектное решение. Сохрани имеющиеся ответы и оставь пробелы открытыми. Для записи вызови save_problem_tree с текущей версией и сохрани остальные ветви.')),
    'cases': ('solution-cases',
              ('Compare candidate solutions for an ML design and prepare cases with acceptance criteria.',
               'Сравни варианты решения ML-задачи и подготовь кейсы с критериями готовности.'),
              ('Use get_cases for the source answers and version. Include a baseline and show which answers justify each case. Present the options for selection before using save_cases. Merge selected changes into the existing list.',
               'Получи ответы и версии через get_cases. Добавь базовый вариант и покажи, на каких ответах основан каждый кейс. Дай выбрать варианты перед вызовом save_cases. Добавь выбранные изменения к сохранённому списку.')),
    'research': ('solution-research',
                 ('Find and assess real implementations and research relevant to a specific ML solution.',
                  'Найди и оцени реальные реализации и исследования для выбранного ML-решения.'),
                 ('Verify the sources and compare business and technical fit separately. Use public search terms that omit private names and data. With an authorized search, research_case can use the configured provider and public search. Keep verified findings linked to their sources.',
                  'Проверь источники и отдельно оцени сходство бизнес-задачи и технических условий. Исключи из публичных запросов внутренние имена и данные. Для разрешённого поиска research_case может использовать настроенную модель и публичный поиск. Привяжи выводы к источникам.')),
    'metrics': ('metric-hierarchy',
                ('Build or check an ML metric hierarchy, including measurement windows and guardrails.',
                 'Построй или проверь иерархию ML-метрик, окна измерения и защитные метрики.'),
                ('Connect the objective to the primary metric, guardrails and proxies. For each metric specify its population, calculation, window and validation. Compare with the saved definitions before using save_metric_tree with the current revision.',
                 'Свяжи цель с основной метрикой, ограничителями и прокси. Укажи выборку, формулу, окно и проверку каждой метрики. Перед вызовом save_metric_tree сравни изменения с сохранёнными определениями и используй текущую версию.')),
    'compose': ('draft-design-doc',
                ('Draft selected sections of an ML design document from saved decisions and metrics.',
                 'Собери выбранные разделы ML дизайн-дока по решениям, ответам и метрикам.'),
                ('Use get_document_sources to check the source versions before composing. Distinguish confirmed decisions from open questions and show citations for each section. Use save_document with section_sources to cite answers, cases and metrics by their IDs and source_versions from get_task. Use the exact section keys exposed by save_document. Apply only selected sections.',
                 'Проверь версии источников через get_document_sources. Различай подтверждённые решения и открытые вопросы, покажи источники каждого раздела. Через save_document передай ID ответов, кейсов и метрик в section_sources и версии из get_task в source_versions. Используй ключи разделов из схемы save_document. Сохрани выбранные разделы.')),
    'review': ('review-design-doc',
               ('Review an ML design document for gaps and inconsistencies with its metric and problem sources.',
                'Проверь ML дизайн-док на пробелы и расхождения с деревьями проблем и метрик.'),
               ('Compare the document and its cited source snapshots with the current task. For each finding give the section, an exact quote, the discrepancy and a question for the author. Return the review without editing the document.',
                'Сверь документ и снимки источников с текущей задачей. Для каждого замечания укажи раздел, точную цитату, расхождение и вопрос автору. Верни ревью без правки документа.')),
}


def export_pack(lang, saved=False):
    if saved:
        token = language.set(lang)
        try:
            methods = {key: value['text'] for key, value in
                       tree_methods.method_group(Community(), LOCAL_USER, DEFAULTS).items()}
        finally:
            language.reset(token)
    else:
        methods = english_methods.METHODS if lang == 'en' else DEFAULTS

    index = 0 if lang == 'en' else 1
    common = (
        'If Architector MCP is connected, use list_tasks and get_task to identify the saved task and its current versions. If several tasks match, clarify which task. Without MCP, work with the material the user provides. Save changes only when the user asks.',
        'Если подключён MCP Архитектора, найди сохранённую задачу и её текущие версии через list_tasks и get_task. Если совпало несколько задач, уточни выбор. Без MCP работай с материалом пользователя. Записывай изменения по запросу пользователя.',
    )
    reference = ('Read the [methodology](references/methodology.md) for this stage.',
                 'Открой [методику](references/methodology.md) для этого этапа.')
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        for mode, (slug, descriptions, workflows) in SKILLS.items():
            name = 'architector-' + slug
            description = json.dumps(descriptions[index], ensure_ascii=False)
            entry = (f'---\nname: {name}\ndescription: {description}\n---\n\n'
                     f'{common[index]}\n\n{reference[index]}\n\n{workflows[index]}\n')
            archive.writestr(f'{name}/SKILL.md', entry)
            archive.writestr(f'{name}/references/methodology.md', methods[mode].rstrip() + '\n')
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'ru'), default='en')
    parser.add_argument('--saved', action='store_true', help='Include your saved local methodologies')
    parser.add_argument('--output', type=Path, help='Destination ZIP path')
    args = parser.parse_args()
    output = args.output or Path(f'architector-skills-{args.language}.zip')
    pack = export_pack(args.language, args.saved)
    try:
        with output.open('xb') as file:
            file.write(pack)
    except OSError as exc:
        parser.exit(1, f'{exc}\n')
    print(output.resolve())


if __name__ == '__main__':
    main()

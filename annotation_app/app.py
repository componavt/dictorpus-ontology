"""Streamlit entry point for local, persistent expert annotation."""
import argparse
import copy
import json
import os
import sqlite3
import sys
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from annotation_app.data import (category_response, empty_response, import_response,
                                 load_dataset, read_json, search_catalog)
from annotation_app.export import csv_export, json_export
from annotation_app.store import ConflictError, ReviewStore

ASSESS = {'unreviewed': 'Без оценки', 'fits': 'Подходит', 'partial': 'Частично',
          'no': 'Не подходит', 'unclear': 'Неясно'}
CHANGES = {'expand': 'Расширить', 'narrow': 'Сузить', 'split': 'Разделить', 'other': 'Другая категория'}
OUTCOMES = {'unreviewed': 'Выберите результат', 'selected': 'Выбраны категории',
            'none': 'Ни одна не подходит', 'unclear': 'Данных мало'}
LANGS = {'krl': 'Карельский', 'olo': 'Ливвиковский', 'lud': 'Людиковский', 'vep': 'Вепсский'}
POS = {'NOUN': 'Существительное', 'VERB': 'Глагол', 'ADJ': 'Прилагательное', 'ADV': 'Наречие'}


def arguments():
    parser = argparse.ArgumentParser()
    default = ROOT / 'veplex.work/form_pilot/experiments/results/sememe_review/dependency-control/protocol.json'
    parser.add_argument('--protocol', type=Path, default=Path(os.environ.get('ANNOTATION_PROTOCOL', default)))
    parser.add_argument('--catalog', type=Path, default=Path(os.environ.get('ANNOTATION_CATALOG', ROOT / 'veplex.work/flat_v2/groups.tsv')))
    parser.add_argument('--database', type=Path, default=Path(os.environ.get('ANNOTATION_DATABASE', ROOT / 'veplex.work/annotation/reviews.sqlite3')))
    return parser.parse_args()


@st.cache_resource
def resources(protocol_path, catalog_path, database_path):
    protocol, catalog, dataset = load_dataset(protocol_path, catalog_path)
    store = ReviewStore(database_path)
    cards = protocol['cards']
    by_card = {c['card']: c for c in cards}
    for file in sorted(Path(protocol_path).parent.glob('expert-answers-*.json')):
        for number, earlier in read_json(file).items():
            card = by_card.get(int(number))
            if card is None or earlier['key'] != card['key']:
                raise ValueError(f'Imported answer does not match its card: {number}')
            store.import_once(dataset, card['card'], import_response(card, earlier))
    return protocol, catalog, dataset, store


def validation(answer):
    for entry in answer['categories'].values():
        parent = entry.get('supercategory', {})
        if parent.get('enabled') and not parent.get('name', '').strip():
            return 'Укажите название надкатегории или отключите предложение включения.'
    positive = [v for v in answer['categories'].values() if v['assessment'] in ('fits', 'partial')]
    if answer['outcome'] == 'unreviewed':
        return 'Выберите общий результат карточки.'
    if answer['outcome'] == 'selected' and not positive:
        return 'Оцените хотя бы одну категорию как подходящую или частично подходящую.'
    if answer['outcome'] in ('none', 'unclear') and positive:
        return 'Среди категорий есть положительная оценка. Измените её или общий результат.'
    return None


def main():
    st.set_page_config(page_title='Разметка семем · ВепКар', page_icon=None, layout='wide')
    st.markdown('''<style>
    .block-container {max-width:1120px; padding-top:1.8rem; padding-bottom:3rem;}
    h1,h2,h3 {letter-spacing:-.025em;}
    [data-testid="stMetricValue"] {font-size:1.65rem;}
    [data-testid="stSidebar"] {background:#f2f5f9;}
    [data-testid="stVerticalBlock"] > div:has(> .st-key-sememe_header) {
        position:sticky; top:3.75rem; z-index:100;
    }
    .st-key-sememe_header {
        background:var(--st-background-color, #fff);
        padding:.65rem 0 .8rem;
        border-bottom:1px solid #d5dce5;
        box-shadow:0 6px 8px -8px #64748b;
    }
    .st-key-sememe_header h1 {font-size:1.55rem; padding:0;}
    .st-key-sememe_header h3 {font-size:1.2rem; padding:0;}
    .keyboard-active {outline:2px solid #2563eb; outline-offset:3px;}
    [data-shortcut] {position:relative; padding-top:.8rem;}
    [data-shortcut]::after {
        content:attr(data-shortcut); position:absolute; top:0; right:4px;
        font-size:.65rem; line-height:1; opacity:.7;
    }
    </style>''', unsafe_allow_html=True)
    args = arguments()
    try:
        protocol, catalog, dataset, store = resources(str(args.protocol), str(args.catalog), str(args.database))
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        st.error('Не удалось открыть карточки или базу ответов.')
        st.code(str(exc))
        st.stop()
    cards = protocol['cards']
    by_number = {c['card']: c for c in cards}
    records = store.all(dataset)
    done = sum(r['response']['completed'] for r in records.values())
    if 'position' not in st.session_state:
        first = next((c['card'] for c in cards if not records.get(c['card'], {}).get('response', {}).get('completed')), cards[0]['card'])
        st.session_state.position = first
    if st.session_state.position not in by_number:
        st.session_state.position = cards[0]['card']
    number = st.session_state.position
    card = by_number[number]
    record = store.get(dataset, number)
    revision = record['revision'] if record else 0
    answer = record['response'] if record else empty_response()
    if st.session_state.get('loaded') != (dataset, number):
        for key in list(st.session_state):
            if key.startswith('edit:'):
                del st.session_state[key]
        st.session_state.loaded = (dataset, number)
        st.session_state.revision = revision
    stale = st.session_state.revision != revision

    def persist(updated, event='edit'):
        try:
            new_revision = store.save(dataset, number, updated, st.session_state.revision, event)
            st.session_state.revision = new_revision
            st.session_state.pop('save_error', None)
            return True
        except ConflictError:
            st.session_state.save_error = 'Карточка изменена в другом окне. Обновите её перед редактированием.'
        except (OSError, sqlite3.Error) as exc:
            st.session_state.save_error = f'Не удалось сохранить ответ: {exc}'
        return False

    def update(path, key):
        stored = store.get(dataset, number)
        updated = copy.deepcopy(stored['response'] if stored else empty_response())
        for entry in updated['categories'].values():
            entry.setdefault('supercategory', category_response()['supercategory'])
        node = updated
        for item in path[:-1]:
            node = node[item]
        value = st.session_state[key]
        if path[-1] == 'assessment' and value is None:
            value = 'unreviewed'
            st.session_state[key] = value
        node[path[-1]] = value
        if path[-1] == 'target' and 'supercategory' in path:
            match = next((gid for gid, item in catalog.items()
                          if item['name_ru'].strip().casefold() == str(value or '').strip().casefold()), None)
            parent_id = value if value in catalog else match
            if parent_id == path[1]:
                node.update(target=None, parent_id=None, name='')
                st.session_state[key] = None
            else:
                node.update(parent_id=parent_id,
                            name=catalog[parent_id]['name_ru'] if parent_id else str(value or '').strip())
        if path[0] == 'categories' and path[-1] == 'assessment':
            if node['assessment'] in ('fits', 'partial'):
                updated['outcome'] = 'selected'
            elif updated['categories'] and all(v['assessment'] == 'no' for v in updated['categories'].values()):
                updated['outcome'] = 'none'
            elif updated['outcome'] == 'selected' and not any(v['assessment'] in ('fits', 'partial') for v in updated['categories'].values()):
                updated['outcome'] = 'unreviewed'
            elif updated['outcome'] == 'none' and node['assessment'] != 'no':
                updated['outcome'] = 'unreviewed'
        updated['completed'] = False
        if path[0] == 'categories' and path[-1] == 'assessment':
            st.session_state['edit:outcome'] = updated['outcome']
        persist(updated)

    def field_key(*path):
        key = 'edit:' + ':'.join(map(str, path))
        if key not in st.session_state:
            value = answer
            for item in path:
                value = value[item]
            st.session_state[key] = value
        return key

    def change_position(value):
        st.session_state.position = value
        st.rerun()

    with st.sidebar:
        st.title('ВепКар')
        st.caption('Экспертная разметка семем')
        st.metric('Завершено', f'{done} / {len(cards)}')
        st.progress(done / len(cards))
        st.caption(f'Осталось {len(cards) - done}')
        mode = st.radio('Режим', ['Эксперимент', 'Обсуждение'], help='В обсуждении свидетельства поиска открываются после завершения карточки.')
        filter_name = st.selectbox('Показать карточки', ['Все', 'Без ответа', 'Черновики', 'Завершённые'])
        def included(c):
            r = records.get(c['card'])
            return (filter_name == 'Все' or
                    filter_name == 'Без ответа' and r is None or
                    filter_name == 'Черновики' and r is not None and not r['response']['completed'] or
                    filter_name == 'Завершённые' and r is not None and r['response']['completed'])
        visible = [c['card'] for c in cards if included(c)]
        if visible:
            target = st.selectbox('Перейти к карточке', visible, index=visible.index(number) if number in visible else 0,
                                  format_func=lambda n: f"{n}. {by_number[n]['lemma']}")
            if st.button('Открыть карточку', use_container_width=True):
                change_position(target)
        else:
            st.caption('В этом списке пока пусто.')
        if st.button('Первая незавершённая', use_container_width=True):
            target = next((c['card'] for c in cards if not records.get(c['card'], {}).get('response', {}).get('completed')), number)
            change_position(target)
        with st.expander('Экспорт ответов'):
            st.download_button('Скачать JSON', json_export(dataset, cards, catalog, records),
                               'expert-answers.json', 'application/json', use_container_width=True)
            st.download_button('Скачать CSV', csv_export(dataset, cards, records),
                               'expert-answers.csv', 'text/csv', use_container_width=True)
        st.caption('Изменения сохраняются автоматически. Завершение карточки подтверждается отдельно.')

    with st.container(key='sememe_header', gap='small'):
        st.caption(f'Карточка {number} из {len(cards)} · {LANGS.get(card["key"].split(":")[0], "")} · {POS.get(card["pos"], card["pos"])}')
        st.title(card['lemma'])
        st.markdown(f'### {card["gloss"]}')
    examples = card.get('example', '')
    if examples:
        st.info(examples)
    st.caption(f"{'Завершена' if answer['completed'] else 'Черновик' if record else 'Ожидает ответа'} · {card['key']}")
    if stale or st.session_state.get('save_error'):
        st.error(st.session_state.get('save_error', 'Карточка изменена в другом окне. Загрузите актуальную версию.'))
        if st.button('Загрузить актуальную версию'):
            st.session_state.pop('loaded', None)
            st.session_state.pop('save_error', None)
            st.rerun()
        st.stop()
    if record:
        st.caption(f'Сохранено · версия {revision}')

    # Register offered entries once without marking the response as completed.
    offered = {g['group_id']: g for g in card['choices'].values()}
    missing = set(offered) - set(answer['categories'])
    if missing:
        updated = copy.deepcopy(answer)
        for group_id in missing:
            updated['categories'][group_id] = category_response()
        if persist(updated, 'prepare'):
            st.rerun()
        st.stop()

    st.subheader('Категории')
    st.caption('Оцените подходящие варианты. Непросмотренные можно оставить без оценки.')
    st.caption('Клавиатура: 1–5 — оценка выделенной категории; ↓ / ↑ — следующая / предыдущая категория. В полях ввода сочетания отключены.')
    available = list(offered) + [k for k in answer['categories'] if k not in offered]
    for group_id in available:
        category = catalog.get(group_id)
        if category is None:
            continue
        entry = answer['categories'][group_id]
        entry.setdefault('supercategory', category_response()['supercategory'])
        with st.container(border=True, key=f'rating_category_{group_id}'):
            st.markdown(f'**{category["name_ru"]}**')
            st.write(category['definition_ru'])
            if category['boundary_notes_ru']:
                st.caption(category['boundary_notes_ru'])
            if entry['source'] == 'search':
                st.caption('Добавлено через поиск по справочнику')
            path = ('categories', group_id, 'assessment')
            key = field_key(*path)
            st.segmented_control('Оценка категории', list(ASSESS), format_func=ASSESS.get,
                                 key=key, on_change=update, args=(path, key), selection_mode='single')
            path = ('categories', group_id, 'supercategory', 'enabled'); key = field_key(*path)
            st.checkbox('Сохранить категорию и включить в надкатегорию', key=key,
                        on_change=update, args=(path, key))
            parent = entry['supercategory']
            if parent['enabled']:
                path = ('categories', group_id, 'supercategory', 'target'); key = field_key(*path)
                st.selectbox('Надкатегория: найти или ввести новое название',
                             [gid for gid in catalog if gid != group_id], index=None,
                             format_func=lambda value: catalog[value]['name_ru'] if value in catalog else value,
                             accept_new_options=True, filter_mode='contains',
                             placeholder='Начните вводить название…', key=key,
                             on_change=update, args=(path, key),
                             help='Поиск по подстроке без учёта регистра. Выберите существующую категорию или подтвердите новое название клавишей Enter.')
                if parent['name']:
                    st.caption(f"{'Существующая надкатегория' if parent['parent_id'] else 'Предложение новой надкатегории'}: {parent['name']}. Исходная категория сохраняется.")
                path = ('categories', group_id, 'supercategory', 'assign_sememe'); key = field_key(*path)
                st.checkbox('Отнести текущую семему к этой надкатегории', key=key,
                            on_change=update, args=(path, key))
                st.caption('Оценка выше относится к исходной категории. Предложение надкатегории сохраняется отдельно и не меняет справочник автоматически.')
            # Deselection is interpreted as returning to an unreviewed entry.
            with st.expander('Рекомендация и свидетельства', expanded=bool(entry['changes'] or entry['note'])):
                path = ('categories', group_id, 'changes'); key = field_key(*path)
                st.multiselect('Изменить категорию', list(CHANGES), format_func=CHANGES.get,
                               key=key, on_change=update, args=(path, key))
                path = ('categories', group_id, 'conditional'); key = field_key(*path)
                st.checkbox('Подходит при условии изменения категории', key=key, on_change=update, args=(path, key))
                if entry['changes']:
                    path = ('categories', group_id, 'proposed_name'); key = field_key(*path)
                    st.text_input('Предлагаемое название', key=key, on_change=update, args=(path, key))
                path = ('categories', group_id, 'note'); key = field_key(*path)
                st.text_area('Пояснение', key=key, on_change=update, args=(path, key), height=90)
                path = ('categories', group_id, 'evidence_choice'); key = field_key(*path)
                evidence_options = ['', 'gloss'] + (['example', 'both'] if examples else [])
                st.selectbox('Основание оценки', evidence_options,
                             format_func={'': 'Не указано', 'gloss': 'Толкование', 'example': 'Пример', 'both': 'Толкование и пример'}.get,
                             key=key, on_change=update, args=(path, key))
                if examples:
                    for source, label in [('gloss', 'Оценка по толкованию'), ('example', 'Оценка по примеру')]:
                        entry['source_evidence'].setdefault(source, 'unreviewed')
                        path = ('categories', group_id, 'source_evidence', source)
                        key = field_key(*path)
                        st.selectbox(label, list(ASSESS), format_func=ASSESS.get, key=key,
                                     on_change=update, args=(path, key))

    keyboard_script = (Path(__file__).parent / 'keyboard.html').read_text()
    components.html(keyboard_script.replace('__CARD_TOKEN__', json.dumps(f'{dataset}:{number}')), height=0)

    with st.expander('Найти категорию во всём справочнике'):
        query = st.text_input('Поиск по названию и определению')
        matches = search_catalog(catalog, query)
        if query and not matches:
            st.caption('Совпадений нет. Можно предложить новую категорию ниже.')
        if matches:
            selected = st.selectbox('Результаты поиска', matches, format_func=lambda k: catalog[k]['name_ru'])
            st.write(catalog[selected]['definition_ru'])
            if st.button('Добавить к карточке', disabled=selected in answer['categories']):
                updated = copy.deepcopy(answer)
                updated['categories'][selected] = category_response('search')
                updated['completed'] = False
                if persist(updated, 'add_search_category'):
                    st.rerun()

    st.subheader('Итог карточки')
    path = ('outcome',); key = field_key(*path)
    st.radio('Общий результат', list(OUTCOMES), format_func=OUTCOMES.get, key=key,
             on_change=update, args=(path, key), horizontal=True)
    with st.expander('Предложить категорию или изменить иерархию', expanded=bool(answer['recommendations'])):
        for index, rec in enumerate(answer['recommendations']):
            st.markdown(f'**Предложение {index + 1}**')
            path = ('recommendations', index, 'changes'); key = field_key(*path)
            st.multiselect('Изменение', list(CHANGES), format_func=CHANGES.get, key=key,
                           on_change=update, args=(path, key))
            path = ('recommendations', index, 'proposed_name'); key = field_key(*path)
            st.text_input('Новое название', key=key, on_change=update, args=(path, key))
            path = ('recommendations', index, 'targets'); key = field_key(*path)
            st.multiselect('Связанные категории', list(catalog), format_func=lambda k: catalog[k]['name_ru'],
                           key=key, on_change=update, args=(path, key))
            path = ('recommendations', index, 'text'); key = field_key(*path)
            st.text_area('Комментарий к предложению', key=key, on_change=update, args=(path, key))
        if st.button('Добавить предложение'):
            updated = copy.deepcopy(answer)
            updated['recommendations'].append(dict(changes=['other'], proposed_name='', targets=[], text=''))
            updated['completed'] = False
            if persist(updated, 'add_recommendation'):
                st.rerun()
    path = ('note',); key = field_key(*path)
    st.text_area('Общее замечание', key=key, on_change=update, args=(path, key), height=90)
    if answer.get('legacy'):
        with st.expander('Ранее полученный ответ'):
            st.write(answer['legacy'].get('raw', ''))
            st.write(answer['legacy'].get('recommendation', ''))
    position = [c['card'] for c in cards].index(number)
    left, center, right = st.columns([1, 1, 2])
    if left.button('Назад', disabled=position == 0, use_container_width=True):
        change_position(cards[position - 1]['card'])
    if center.button('Пропустить', disabled=position == len(cards) - 1, use_container_width=True):
        change_position(cards[position + 1]['card'])
    if right.button('Сохранить и дальше', type='primary', use_container_width=True):
        issue = validation(answer)
        if issue:
            st.error(issue)
        else:
            updated = copy.deepcopy(answer)
            updated['completed'] = True
            if persist(updated, 'complete'):
                if position < len(cards) - 1:
                    change_position(cards[position + 1]['card'])
                else:
                    st.success('Последняя карточка сохранена.')
                    st.rerun()
    if mode == 'Обсуждение':
        if answer['completed']:
            with st.expander('Свидетельства поиска'):
                names = {'whole': 'Полное толкование', 'dependency': 'С учётом зависимостей'}
                for name, ids in card.get('ranks', {}).items():
                    st.markdown(f'**{names.get(name, name)}**')
                    for rank, group_id in enumerate(ids, 1):
                        st.write(f'{rank}. {catalog[group_id]["name_ru"]}')
                st.write('Синтаксический разбор')
                st.json(card.get('dependencies', []), expanded=False)
        else:
            st.caption('Завершите карточку, чтобы открыть свидетельства поиска.')
    with st.expander('История изменений'):
        history = store.history(dataset, number)
        event_names = {'edit': 'Правка', 'import': 'Импорт прежнего ответа', 'prepare': 'Подготовка карточки',
                       'complete': 'Завершение', 'add_search_category': 'Категория из поиска',
                       'add_recommendation': 'Новое предложение'}
        for revision in history[:30]:
            event = event_names.get(revision['event'], revision['event'])
            st.caption(f"Версия {revision['revision']} · {revision['updated_at']} · {event}")
            st.json(revision['response'], expanded=False)
        if not history:
            st.caption('Изменений пока нет.')


if __name__ == '__main__':
    main()

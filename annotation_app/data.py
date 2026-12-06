"""Load immutable experiment inputs and preserve earlier expert answers."""
import csv
import hashlib
import json
import re
from pathlib import Path


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_dataset(protocol_path, catalog_path):
    protocol_path = Path(protocol_path)
    catalog_path = Path(catalog_path)
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    with catalog_path.open(encoding='utf-8', newline='') as stream:
        catalog = {row['group_id']: row for row in csv.DictReader(stream, delimiter='\t')}
    expected = protocol.get('catalog_sha256')
    if expected and hashlib.sha256(catalog_path.read_bytes()).hexdigest() != expected:
        raise ValueError('Catalog differs from the frozen experiment version')
    cards = protocol['cards']
    numbers = [card['card'] for card in cards]
    if len(set(numbers)) != len(numbers) or not cards:
        raise ValueError('Card identifiers must be unique and the deck must be nonempty')
    for card in cards:
        for category in card['choices'].values():
            if category != catalog.get(category['group_id']):
                raise ValueError('A displayed category differs from the frozen catalog')
    return protocol, catalog, hashlib.sha256(protocol_bytes).hexdigest()


def empty_response():
    return dict(outcome='unreviewed', completed=False, categories={}, recommendations=[],
                note='', source_evidence={}, evidence_choice='', legacy=None)


def category_response(source='offered'):
    return dict(assessment='unreviewed', changes=[], note='', proposed_name='',
                conditional=False, source=source, evidence_choice='', source_evidence={},
                supercategory=dict(enabled=False, target=None, parent_id=None, name='', assign_sememe=False))


def import_response(card, earlier):
    response = empty_response()
    response['legacy'] = earlier
    response['completed'] = True
    raw = earlier.get('raw', '')
    number = str(card['card'])
    tail = raw[len(number):] if raw.startswith(number) else raw
    none = earlier.get('none_acceptable', tail.startswith('N'))
    selected = earlier.get('chosen_ids', [])
    response['outcome'] = 'none' if none else 'selected' if selected else 'unclear'
    letters = {value['group_id']: letter for letter, value in card['choices'].items()}
    refs = list(earlier.get('reference_ids', []))
    changes = []
    if '+' in tail:
        changes.append('expand')
    if '->' in tail:
        changes.append('other')
    if '/' in tail:
        changes.append('split')
    # Historic codes sometimes referenced multiple children after an arrow.
    arrow = tail.split('->', 1)[1] if '->' in tail else ''
    for letter in re.findall(r'\b[A-Z]\b', arrow.split('"')[0]):
        if letter in card['choices']:
            refs.append(card['choices'][letter]['group_id'])
    conditional = earlier.get('conditional', bool(selected and ('+' in tail or '->' in tail)))
    for group_id in selected:
        entry = category_response()
        entry.update(assessment='fits', conditional=conditional, changes=changes,
                     note=earlier.get('recommendation', ''))
        response['categories'][group_id] = entry
    response['note'] = earlier.get('recommendation', '')
    if response['note']:
        response['recommendations'].append(dict(
            changes=changes or ['other'], text=response['note'], targets=list(dict.fromkeys(refs or selected)),
            proposed_name=''))
    if set(selected) - set(letters):
        raise ValueError('Imported answer references a category outside its card')
    return response


def search_catalog(catalog, query):
    terms = query.casefold().split()
    if not terms:
        return []
    matches = []
    for group_id, category in catalog.items():
        text = ' '.join(category.values()).casefold()
        if all(term in text for term in terms):
            matches.append(group_id)
    return matches

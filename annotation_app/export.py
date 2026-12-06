"""Export current answers together with dataset identity and evidence provenance."""
import csv
import io
import json


def json_export(dataset, cards, catalog, records):
    return json.dumps(dict(schema_version=1, dataset_sha256=dataset,
        categories=catalog, answers=[dict(card=c['card'], sememe_key=c['key'], lemma=c['lemma'],
            gloss=c['gloss'], pos=c['pos'], record=records[c['card']])
            for c in cards if c['card'] in records]), ensure_ascii=False, indent=2)


def csv_export(dataset, cards, records):
    stream = io.StringIO(newline='')
    fields = ['dataset_sha256', 'card', 'sememe_key', 'lemma', 'gloss', 'pos', 'completed',
              'outcome', 'category_id', 'assessment', 'source', 'conditional', 'changes',
              'proposed_name', 'category_note', 'evidence_choice', 'source_evidence',
              'supercategory', 'card_note', 'recommendations', 'legacy', 'revision', 'updated_at']
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for card in cards:
        record = records.get(card['card'])
        if record is None:
            continue
        answer = record['response']
        categories = answer['categories'] or {'': {}}
        for group_id, category in categories.items():
            writer.writerow(dict(dataset_sha256=dataset, card=card['card'], sememe_key=card['key'],
                lemma=card['lemma'], gloss=card['gloss'], pos=card['pos'],
                completed=answer['completed'], outcome=answer['outcome'], category_id=group_id,
                assessment=category.get('assessment', ''), source=category.get('source', ''),
                conditional=category.get('conditional', False), changes=json.dumps(category.get('changes', [])),
                proposed_name=category.get('proposed_name', ''), category_note=category.get('note', ''),
                evidence_choice=category.get('evidence_choice', ''),
                source_evidence=json.dumps(category.get('source_evidence', {}), ensure_ascii=False),
                supercategory=json.dumps(category.get('supercategory', {}), ensure_ascii=False),
                card_note=answer['note'], recommendations=json.dumps(answer['recommendations'], ensure_ascii=False),
                legacy=json.dumps(answer['legacy'], ensure_ascii=False), revision=record['revision'],
                updated_at=record['updated_at']))
    return '\ufeff' + stream.getvalue()

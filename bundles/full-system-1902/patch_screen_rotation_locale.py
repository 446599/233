"""Add rotation labels to the packaged Chinese runtime pack without dropping custom translations."""
import sys
from pathlib import Path
from xml.etree import ElementTree

LABELS = {
    'Rotate empty slots: On': '空槽旋转：开',
    'Rotate empty slots: Off': '空槽旋转：关',
}


def patch(root):
    path = Path(root) / 'ui_xml/translations/zh.xml'
    text = path.read_text(encoding='utf-8')
    parsed = ElementTree.fromstring(text)
    existing = {}
    for element in parsed.iter('translation'):
        tag = element.get('tag')
        if tag in LABELS:
            if tag in existing:
                raise ValueError('Duplicate rotation translation: ' + tag)
            existing[tag] = element.get('zh')
    for tag, value in existing.items():
        if value != LABELS[tag]:
            raise ValueError('Unexpected rotation translation: ' + tag)
    missing = [tag for tag in LABELS if tag not in existing]
    if not missing:
        return
    if text.count('</translations>') != 1:
        raise ValueError('Unexpected Chinese runtime translation pack')
    additions = ''.join(f'  <translation tag="{tag}" zh="{LABELS[tag]}"/>\n' for tag in missing)
    updated = text.replace('</translations>', additions + '</translations>')
    ElementTree.fromstring(updated)
    path.write_text(updated, encoding='utf-8')


if __name__ == '__main__':
    patch(sys.argv[1])

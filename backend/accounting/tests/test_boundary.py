"""The accounting core is generic: nothing in accounting/ may know about flocks, eggs or a specific
business. Apps plug in through registries (ledger.STOCK_VALUER, statement.register, allocation.register)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = re.compile(r"flock|(?<![a-z])eggs?(?![a-z])|EGG|(?<![a-z])hens?(?![a-z])|(?<![a-z])birds?(?![a-z])|(?<![a-z])sheds?(?![a-z])"
                   r"|(?<![a-z])trays?(?![a-z])|layer|chicken|'feeds'", re.IGNORECASE)
APP_IMPORT = re.compile(r'^\s*(from|import)\s+(layer_farm|chicken_center|inventory|invoicing)\b', re.MULTILINE)

def _sources():
    for path in ROOT.rglob('*.py'):
        rel = path.relative_to(ROOT).as_posix()
        if not rel.startswith(('tests/', 'migrations/')):
            yield rel, path.read_text()


def test_nothing_in_the_core_knows_about_an_apps_business():
    found = {rel: sorted({m.group(0) for m in WORDS.finditer(text)}) for rel, text in _sources()
             if WORDS.search(text)}
    assert found == {}


def test_the_core_imports_no_app():
    assert [rel for rel, text in _sources() if APP_IMPORT.search(text)] == []

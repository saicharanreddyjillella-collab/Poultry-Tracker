"""A frozen copy of the built-in businesses as they were when migration 0008 made their rows. Migrations use this,
not the live data, so an old database upgrades the way it always did.

What each built-in business's settings were before they became data (B1): the old built-in names,
and the server environment variables that overrode them.

Used by the migration that creates the Business rows, and — for one release — as the answer when a
row is missing. No models here, so a migration can import it safely."""
import os

NAMES = {'chicken_center': 'Sai Charan Chicken Center', 'feeds': 'Sai Ram Feeds',
         'layer': 'Sai Ram Layer Farm', 'common': 'Common / Shared'}
PREFIXES = {'layer': 'SRL', 'feeds': 'SRF', 'chicken_center': 'SCC', 'common': 'GEN'}
CODES = tuple(NAMES)


def defaults(code):
    env = os.environ.get
    prefix = env(f'INVOICE_PREFIX_{code.upper()}') or PREFIXES.get(code, 'INV')
    periodic = env('PERIODIC_STOCK_BUSINESSES', 'layer').split(',')
    name = NAMES.get(code, code)
    signed = env(f'WHATSAPP_NAME_{code.upper()}')
    if not signed:
        chicken = env('WHATSAPP_BUSINESS_NAME') or NAMES['chicken_center']
        signed = chicken if code in ('chicken_center', 'common') else name
    return {
        'name': name,
        'invoice_prefix': prefix,
        'bill_prefix': f'{prefix}-B',
        'stock_method': 'PERIODIC' if code in [p.strip() for p in periodic] else 'PERPETUAL',
        'whatsapp_name': signed,
    }

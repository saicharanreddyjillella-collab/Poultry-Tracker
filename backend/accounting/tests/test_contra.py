"""Contra (B3): money moved between cash and bank ledgers, and nothing else."""
import datetime
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command

from accounting.models import Account, AccountGroup, Business, Entry
from accounting.services import post_contra, trial_balance

D = Decimal
DAY = datetime.date(2026, 6, 10)


@pytest.fixture
def books(db):
    call_command('seed_accounts', verbosity=0)
    Business.objects.create(code='dairy', name='Test Dairy')


def bal(code):
    return Account.objects.get(code=code).balance(business='dairy')


def test_a_deposit_moves_money_from_cash_to_bank_and_nothing_else(books):
    v = post_contra(date=DAY, from_account='CASH', to_account='BANK', amount=5000, business='dairy')
    assert v.type == 'CONTRA' and v.business == 'dairy'
    assert (bal('BANK'), bal('CASH')) == (5000, -5000)
    assert Entry.objects.filter(voucher=v).count() == 2 and not Entry.objects.filter(voucher=v, party__isnull=False).exists()
    tb = trial_balance(business='dairy')
    assert tb['balanced']


def test_a_bank_ledger_the_owner_added_works_too(books):
    Account.objects.create(code='SBI', name='SBI current account', group=AccountGroup.objects.get(code='bank'),
                           business='common')
    post_contra(date=DAY, from_account='BANK', to_account='SBI', amount=D('250.50'), business='dairy')
    assert bal('SBI') == D('250.50')


@pytest.mark.parametrize('src, dest, amount, why', [
    ('CASH', 'CASH', 100, 'two different'),
    ('CASH', 'EGGSALES', 100, 'not a cash or bank'),
    ('DEBTORS', 'BANK', 100, 'not a cash or bank'),
    ('CASH', 'BANK', 0, 'more than zero'),
    ('CASH', 'BANK', -5, 'more than zero'),
])
def test_it_refuses_what_is_not_a_move_between_cash_and_bank(books, src, dest, amount, why):
    with pytest.raises(ValidationError, match=why):
        post_contra(date=DAY, from_account=src, to_account=dest, amount=amount, business='dairy')
    assert not Entry.objects.exists()


def test_closed_books_refuse_it(books):
    from accounting.models import BookLock
    BookLock.objects.create(business='dairy', closed_through=DAY)
    with pytest.raises(ValidationError, match='closed'):
        post_contra(date=DAY, from_account='CASH', to_account='BANK', amount=1, business='dairy')

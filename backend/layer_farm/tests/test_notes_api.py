"""Contra and credit notes through the API, with real tokens: who may do what (B3)."""
import datetime

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounting.models import Account, Party, Voucher
from core.models import AppRole
from invoicing.models import Invoice
from invoicing.services import create_invoice

TODAY = datetime.date.today()


def client_for(user):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f'Bearer {RefreshToken.for_user(user).access_token}')
    return c


@pytest.fixture
def manager(db):
    call_command('seed_accounts', verbosity=0)
    u = User.objects.create_user('meena', password='x')
    AppRole.objects.create(user=u, app='layer', role='manager')
    return client_for(u)


@pytest.fixture
def invoice(manager):
    trader = Party.objects.create(name='T', business='layer', control_account=Account.objects.get(code='DEBTORS'))
    return create_invoice(kind='SALE', business='layer', party=trader, date=TODAY, lines=[
        {'description': 'Eggs', 'qty': 10, 'unit_label': 'trays', 'rate': 150, 'account': 'EGGSALES'}])


def test_a_manager_moves_money_but_only_the_owner_undoes_it(manager, admin_user):
    r = manager.post('/api/accounting/contra/', {'business': 'layer', 'date': str(TODAY), 'from_account': 'CASH',
                                                 'to_account': 'BANK', 'amount': 100}, format='json')
    assert r.status_code == 201, r.content
    vid = r.json()['id']
    assert manager.post(f'/api/layer/reverse/contra/{vid}/').status_code == 403
    assert client_for(admin_user).post(f'/api/layer/reverse/contra/{vid}/').status_code == 200
    assert Voucher.objects.get(id=vid).is_reversed


def test_a_manager_cannot_move_money_in_another_business(manager):
    r = manager.post('/api/accounting/contra/', {'business': 'chicken_center', 'date': str(TODAY),
                                                 'from_account': 'CASH', 'to_account': 'BANK', 'amount': 1}, format='json')
    assert r.status_code == 403


def test_a_manager_makes_a_credit_note_and_only_the_owner_cancels_it(manager, admin_user, invoice):
    body = {'kind': 'CRN', 'business': 'layer', 'against': invoice.id, 'date': str(TODAY),
            'lines': [{'against_line': invoice.lines.get().id, 'qty': 2}]}
    r = manager.post('/api/invoicing/invoices/note/', body, format='json')
    assert r.status_code == 201, r.content
    note = r.json()
    assert note['total'] == '300.00' and note['against_number'] == invoice.number and note['status'] == 'note'
    assert manager.get(f"/api/invoicing/invoices/{invoice.id}/").json()['credited'] == 300
    assert manager.post(f"/api/invoicing/invoices/{note['id']}/cancel/").status_code == 403
    assert client_for(admin_user).post(f"/api/invoicing/invoices/{note['id']}/cancel/").status_code == 200


def test_a_note_names_a_business_the_user_may_use(manager, invoice):
    body = {'kind': 'CRN', 'business': 'chicken_center', 'against': invoice.id, 'date': str(TODAY),
            'lines': [{'against_line': invoice.lines.get().id, 'qty': 1}]}
    assert manager.post('/api/invoicing/invoices/note/', body, format='json').status_code == 403
    body['business'] = 'layer'
    del body['against']
    body.update({'party': invoice.party_id, 'lines': [{'against_line': 1, 'qty': 1}]})
    assert manager.post('/api/invoicing/invoices/note/', body, format='json').status_code == 400

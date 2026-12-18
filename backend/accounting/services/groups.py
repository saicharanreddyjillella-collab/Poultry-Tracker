"""The chart-of-accounts rules (B2): filing a ledger, and what the owner may move where."""
from django.core.exceptions import ValidationError

from .. import group_defaults as gd, registry
from ..models import AccountGroup


class NeedsConfirm(ValidationError):
    """The change is allowed but alters how the books are read: the screen must ask first."""


def derive(group):
    """(ledger type, P&L group) a ledger under this group gets."""
    ledger_type = 'EQUITY' if group.root().code == 'capital' else group.nature
    pnl = 'NETS' if group.nets_to_zero else 'COGS' if group.nature == 'EXPENSE' and group.affects_gross_profit else 'OPEX'
    return ledger_type, pnl


def settle(account):
    """Called on every ledger save: file a ledger that has no group, then set its type and P&L group from it."""
    if account.group_id is None:
        gd.create_groups(AccountGroup)
        code = gd.group_for(account.code, account.type or 'ASSET', account.pnl_group)
        account.group = AccountGroup.objects.get(code=code)
    account.type, account.pnl_group = derive(account.group)


def file_unfiled():
    """File any ledger still without a group (run at every start by seed_accounts)."""
    from ..models import Account
    n = 0
    for acc in Account.objects.filter(group=None):
        acc.save()
        n += 1
    return n


def is_builtin(account):
    return account.code in registry.LEDGER_GROUP


def check_ledger_move(account, group, confirmed):
    """Why this ledger can't go in that group — or NeedsConfirm when it can, but changes its type."""
    if group.business and account.business != group.business:
        raise ValidationError(f"{group.name} belongs to one business; {account.code} is "
                              f"{'shared' if account.business == 'common' else 'another business'}'s.")
    was_netted = account.group is not None and account.group.nets_to_zero
    if was_netted != group.nets_to_zero:
        netting = account.group if was_netted else group
        raise ValidationError(f"Ledgers in '{netting.name}' stay there, and nothing else goes in: each is offset "
                              "against a matching entry, so moving one would put the business's profit out.")
    new_type, new_pnl = derive(group)
    type_changes = new_type != account.type
    if type_changes and (is_builtin(account) or account.is_party_control):
        raise ValidationError(f"{account.name} is used by the app's own entries, so it must stay "
                              f"under a {account.get_type_display().lower()} group.")
    if (type_changes or _pnl_changes(account, new_type, new_pnl)) and not confirmed:
        raise NeedsConfirm(f"Moving {account.name} to {group.name} {_what_changes(account, new_type, new_pnl)}: "
                           f"every report, past periods included, will read it that way.")


def _pnl_changes(account, new_type, new_pnl):
    return new_type == 'EXPENSE' and account.type == 'EXPENSE' and new_pnl != account.pnl_group


def _what_changes(account, new_type, new_pnl):
    if new_type != account.type:
        now = dict(type(account).TYPE_CHOICES)[new_type].lower()
        return f"changes it from {account.get_type_display().lower()} to {now}"
    if new_pnl == 'COGS':
        return "moves it into cost of goods sold, above the gross-profit line"
    return "moves it out of cost of goods sold, below the gross-profit line"


def check_group_name(name, business, ignore=None):
    clash = AccountGroup.objects.filter(name__iexact=name.strip())
    if business:
        clash = clash.filter(business__in=['', business])
    if ignore is not None:
        clash = clash.exclude(pk=ignore.pk)
    if clash.exists():
        raise ValidationError(f"There is already a group called {name.strip()}.")


def check_group_move(group, parent, confirmed):
    """Moving the owner's group under another parent."""
    if group.reserved:
        raise ValidationError(f"{group.name} is one of the built-in groups and can't be changed.")
    if parent is None:
        raise ValidationError("A group needs a group to sit under.")
    if parent.pk == group.pk or parent in group.descendants():
        raise ValidationError("A group can't sit inside itself.")
    if parent.nets_to_zero or group.nets_to_zero:
        raise ValidationError(f"Nothing can be moved into or out of '{(parent if parent.nets_to_zero else group).name}'.")
    new_type, new_pnl = derive(parent)
    below = [a for g in [group] + group.descendants() for a in g.accounts.all()]
    if parent.business and group.business and parent.business != group.business:
        raise ValidationError(f"{parent.name} belongs to another business than {group.name}.")
    if parent.business and any(a.business != parent.business for a in below):
        raise ValidationError(f"{parent.name} belongs to one business, but ledgers under {group.name} do not.")
    changing = [a for a in below if a.type != new_type or _pnl_changes(a, new_type, new_pnl)]
    if changing and not confirmed:
        raise NeedsConfirm(f"Moving {group.name} under {parent.name} {_what_changes(changing[0], new_type, new_pnl)} "
                           f"({len(changing)} ledger(s)): every report, past periods included, will read it that way.")


def apply_group_move(group, parent):
    """Move a group and bring everything beneath it in line (nature, flags, ledger types)."""
    group.parent = parent
    group.nature, group.affects_gross_profit = parent.nature, parent.affects_gross_profit
    group.business = group.business or parent.business
    group.save()
    for g in group.descendants():
        g.nature, g.affects_gross_profit = parent.nature, parent.affects_gross_profit
        g.save()
    for g in [group] + group.descendants():
        for acc in g.accounts.all():
            acc.save()

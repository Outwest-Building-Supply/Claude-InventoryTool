"""Per-SmartView settings: name, default filters, item-code column.

Sources:
- Decision record (~/Developer/outwest/docs/OBS-Planner-Rebuild_Decision-Record.md),
  "Hugh's findings (12/8)": SmartView 894 "Planner - Item by Yard Summary v1"
  has filters Branch, Supplier, ProductCode; send all three, "" for blanks.
  SmartView 893 "Planner - MinMax Setup Check by Yard v1".
- Same record: the old connector cut 845 off at ~220 rows; 845 is pulled for
  all yards (blank branch filter).
- original/Planner-Rulebook_Archive_2026-12-05.md: SmartView 837 = open transfers.

Anything marked TODO is not confirmed: confirm the filter names with Hugh.
A wrong or missing filter name may make BisTrack return an error or the wrong
rows, so the connection test reports the row count against TotalCount and the
W1 / LSF25 spot check for 894.
"""

SMARTVIEWS = {
    894: {
        'name': 'Planner - Item by Yard Summary v1',
        # Confirmed by Hugh (decision record): all three, "" for blanks.
        'default_filters': {'Branch': '', 'Supplier': '', 'ProductCode': ''},
        'filters_confirmed': True,
    },
    845: {
        'name': None,  # TODO: confirm the SmartView name with Hugh.
        # All yards = blank branch filter. TODO: confirm the filter name
        # ("Branch" assumed, as on 894) and whether 845 has other filters.
        'default_filters': {'Branch': ''},
        'filters_confirmed': False,
    },
    893: {
        'name': 'Planner - MinMax Setup Check by Yard v1',
        'default_filters': {},  # TODO: confirm filter names with Hugh.
        'filters_confirmed': False,
    },
    837: {
        'name': None,  # Open transfers (rulebook archive 12/5). TODO: confirm name.
        'default_filters': {},  # TODO: confirm filter names with Hugh.
        'filters_confirmed': False,
    },
    846: {'name': None, 'default_filters': {}, 'filters_confirmed': False},  # TODO: confirm with Hugh.
    847: {'name': None, 'default_filters': {}, 'filters_confirmed': False},  # TODO: confirm with Hugh.
    866: {'name': None, 'default_filters': {}, 'filters_confirmed': False},  # TODO: confirm with Hugh.
}

# Header names that may hold the item code, tried in order (compared without
# case, spaces or underscores). TODO: confirm the 894 header name with Hugh.
ITEM_CODE_HEADERS = ('ProductCode', 'Product Code', 'ItemCode', 'Item Code',
                     'Item', 'Code', 'Product')


def default_filters(smartview_id):
    """A copy of the default filters for a SmartView ({} if none known)."""
    sv = SMARTVIEWS.get(smartview_id)
    return dict(sv['default_filters']) if sv else {}


# Header names that may hold the branch (yard) code in 894. TODO: confirm with Hugh.
BRANCH_HEADERS = ('Branch', 'Branch Code', 'BranchCode', 'Branch Name', 'Yard', 'Location')


def find_item_code_column(headers):
    """Return (index, header name) of the item-code column, or (None, None)."""
    return find_column(headers, ITEM_CODE_HEADERS)


def find_branch_column(headers):
    """Return (index, header name) of the branch column, or (None, None)."""
    return find_column(headers, BRANCH_HEADERS)


def find_column(headers, candidates):
    """Return (index, header name) of the first candidate header present, or (None, None)."""
    norm = [h.replace(' ', '').replace('_', '').lower() for h in headers]
    for cand in candidates:
        c = cand.replace(' ', '').replace('_', '').lower()
        if c in norm:
            i = norm.index(c)
            return i, headers[i]
    return None, None

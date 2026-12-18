"""Per-SmartView settings: name, default filters, item-code column.

Sources:
- Decision record (~/Developer/outwest/docs/OBS-Planner-Rebuild_Decision-Record.md),
  "Hugh's findings (12/8)": SmartView 894 "Planner - Item by Yard Summary v1"
  has filters Branch, Supplier, ProductCode; send all three, "" for blanks.
  SmartView 893 "Planner - MinMax Setup Check by Yard v1".
- Same record: the old connector cut 845 off at ~220 rows; 845 is pulled for
  all yards (blank branch filter).
- original/Planner-Rulebook_Archive_2026-12-05.md: SmartView 837 = open transfers.
- Hugh's email (2026-12-17): SmartView 907 "Planner - Product Group by Item v1"
  (filter ProductCode) and 908 "Planner - Open Customer PO Lines v1" (filters
  Branch, ProductCode, Show; send all three, "" for blanks).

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
        # Rulebook v2 sec. 5: 845 Monthly Usage takes Branch, ProductCode,
        # Months; every filter on every call, "" for blanks. Blank Branch =
        # all yards. Blank Months = 36 per the 12/5 archive (not stated in
        # Clean Draft v2), so "" is sent. Live read OK 12/15 (PR probe).
        'default_filters': {'Branch': '', 'ProductCode': '', 'Months': ''},
        'filters_confirmed': True,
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
    # Rulebook v2 sec. 5 (recorded names; live read OK 12/15 (PR probe); was
    # unconfirmed). Branch takes the BisTrack Branch ID (GW 1, Eagle 2,
    # Montrose 4, GJ 6, Durango 8), not the yard code; "" = all yards.
    846: {'name': None, 'filters_confirmed': True,
          'default_filters': {'Branch': '', 'ProductCode': '', 'Supplier': ''}},
    847: {'name': None, 'filters_confirmed': True,
          'default_filters': {'Branch': '', 'ProductCode': '', 'Customer': ''}},
    866: {'name': None, 'filters_confirmed': True,
          'default_filters': {'DateFrom': '', 'DateTo': '', 'Branch': '', 'Supplier': '',
                              'ProductCode': '', 'LatestOnly': ''}},
    # Hugh's email 2026-12-17 (names, filters and columns): read-only, paging
    # off, live in Production for the API user.
    907: {'name': 'Planner - Product Group by Item v1', 'filters_confirmed': True,
          # ProductCode is "starts with"; "" = every product (about 5,000 rows,
          # zz_ codes included and flagged).
          'default_filters': {'ProductCode': ''}},
    908: {'name': 'Planner - Open Customer PO Lines v1', 'filters_confirmed': True,
          # All three filters must be sent, "" for blanks. Branch "" = all
          # yards; ProductCode "" = all. Show "A" (not the default "C"): every
          # open PO line with its Customer PO Y/N flag, not only the flagged
          # ones. The planner then sees the transfer-linked lines and the Saved
          # POs (PO Number 0) itself and decides what to exclude
          # (planner/sheet.py customer_po_lines_from_sv908), instead of
          # BisTrack's flag deciding alone; the probe counts both kinds.
          'default_filters': {'Branch': '', 'ProductCode': '', 'Show': 'A'}},
    # Max's refresh.py / rebuild_data.py (2026-12-17): stock (782), demand (785),
    # lead time (786). TODO: confirm filter names and API access with Hugh.
    782: {'name': None, 'filters_confirmed': False, 'default_filters': {}},
    785: {'name': None, 'filters_confirmed': False, 'default_filters': {}},
    786: {'name': None, 'filters_confirmed': False, 'default_filters': {}},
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

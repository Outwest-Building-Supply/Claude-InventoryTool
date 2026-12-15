"""Stock position math for one item (decision 2: math in code, not in prose).

plan_item() is a pure function: it reads only its argument and returns a
plain dict built in a fixed order, so the same input always gives the same
output (error 10). It never reads the clock, the network or a random source.

Rules it applies (each from the rules tables or RULES.md section 3):
- Free stock = on hand minus allocated to sales orders (error 2; never_out
  check_rule "network FREE stock (on hand minus allocated ...)").
- Network supply = free stock at every yard + open POs. Transfers between
  yards add nothing (error 3; never_out NO0001 check_rule).
- Customer PO lines are not stock: pass open POs after check_customer_po has
  removed them (error 4).
"""


def free_stock(on_hand, allocated):
    """On hand minus allocated. Not clamped: a negative number means more is
    allocated than on hand, which the caller flags for a person."""
    return (on_hand or 0) - (allocated or 0)


def plan_item(inputs):
    """inputs = {'item', 'stock': [{'yard', 'on_hand', 'allocated', 'on_order'}],
    'open_pos': [{'po', 'yard', 'item', 'qty'}], 'open_transfers': [...]}.
    On order comes from open_pos when that key is present, else from the
    stock rows' on_order (never both).

    Returns {'item', 'yards': [{'yard', 'on_hand', 'allocated', 'free',
    'on_order'}] sorted by yard, 'network_free', 'network_on_order',
    'network_supply', 'transfers_in_transit'}. Transfers are reported but never
    added to supply."""
    item = inputs['item']
    yards = []
    for row in sorted(inputs.get('stock', []), key=lambda r: r['yard']):
        yards.append({
            'yard': row['yard'],
            'on_hand': row.get('on_hand', 0) or 0,
            'allocated': row.get('allocated', 0) or 0,
            'free': free_stock(row.get('on_hand'), row.get('allocated')),
            'on_order': row.get('on_order', 0) or 0,
        })
    # One source for on order, never both (no double count): the open PO
    # lines when the caller passes them (key present, even if empty), else
    # the on_order figure on the stock rows.
    if 'open_pos' in inputs:
        network_on_order = sum(p.get('qty', 0) or 0 for p in inputs['open_pos']
                               if p.get('item', item) == item)
    else:
        network_on_order = sum(y['on_order'] for y in yards)
    network_free = sum(y['free'] for y in yards)
    in_transit = sum(t.get('qty', 0) or 0 for t in inputs.get('open_transfers', [])
                     if t.get('item', item) == item)
    return {
        'item': item,
        'yards': yards,
        'network_free': network_free,
        'network_on_order': network_on_order,
        'network_supply': network_free + network_on_order,
        'transfers_in_transit': in_transit,
    }

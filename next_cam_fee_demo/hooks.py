# -*- coding: utf-8 -*-
"""Sample CAM data built from the October 2026 management deck."""
import logging
from datetime import date

_logger = logging.getLogger(__name__)

RATE = 12.0  # 1 USD = 12 GHS, as on the deck

# Legacy Square, defaulters slide: unit, type, owner, fee, owing end Sept, paid Oct, comment
LEGACY = [
    ('LS1', 'Three Bed', 'Nii Kotey', 250, 11132.5, 0,
     'JV partner and not a resident so mostly makes payment when he is around. Mail has been sent to him for a payment plan'),
    ('LS2', 'Two Bed', 'Nii Amasa Djanie', 200, 7692, 0, 'A payment plan has been given'),
    ('LS3', 'Two Bed', 'Adiki Ofeibea Ayitevie', 200, 0, 200, 'Full payment as at month end'),
    ('LS4', 'Studio', 'Sydney Quaye', 180, 400, 300, 'Payment is expected to be deducted from Rental income'),
    ('LS5', 'One Bed', 'Mark Antwi', 180, 2680, 500,
     'Amount is received by in July and the balance is expected to be paid by end of month'),
    ('LS6', 'One Bed', 'Nana Ama Owusu Addo', 180, 2186, 1000, 'Payment is expected to be received by the end of the month'),
    ('LS7', 'Three Bed', 'Debo Kunle Oladimeji', 250, 3350, 1550,
     'Amount is received by in July and the balance is expected to be paid by end of month'),
    ('LS9', 'Two Bed', 'Richard Komeh', 200, 0, 200, 'Full payment as at month end'),
    ('LS10', 'Studio', 'Loius Banon', 180, 1600, 0, 'Payment is expected to be received by the end of the month'),
    ('LS11', 'One Bed', 'Ruth Ghanney', 180, 3240, 0,
     'Homeowner claims a discount was given to her on her payment per month awaiting management for approval and '
     'decision, however she will settle the whole year arears after the discounted amount by the end of May 2026'),
    ('LS12', 'One Bed', 'Mr & Mrs Manu', 180, 4534, 0,
     'Property Manager has reached out to the homeowner awaiting payment after an initial 200 dollar deposit'),
    ('LS13', 'Three Bed', 'Sandra Kusiwaa', 200, 400, 582, 'Payment is expected to be received by the end of the month'),
    ('LS14', 'Two Bed', 'Mr Ken Okine', 200, 200, 0, 'Payment is expected to be received by the end of the month'),
    ('LS15', 'Two Bed', 'William Ayim', 200, 0, 200, 'Full payment as at month end'),
    ('LS16', 'Studio', 'Debo Kunle Oladimeji', 180, 120, 0, 'Payment is expected to be received by the end of the month'),
    ('LS17', 'One Bed', 'Ernest Apenteng', 180, 3346, 500,
     'Property Manager sent the invoice awaiting response and payment by the end of month'),
    ('LS18', 'One Bed', 'Christiana Baidoo', 180, 1220, 100, 'Payment is expected to be deducted from Rental income'),
    ('LS20', 'Three Bed', 'Adiki Ofeibea Ayitevie', 250, 300, 0, 'Two month default payment'),
]
LEGACY_TYPES = {'Studio': 180, 'One Bed': 180, 'Two Bed': 200, 'Three Bed': 250}

# Legacy Square year-to-date slide (USD): received in month, expenses in month
LEGACY_HISTORY = {
    1: (200.00, 2619.71), 2: (3380.00, 2769.11), 3: (2600.00, 2658.46), 4: (3900.00, 3213.65),
    5: (3600.00, 3498.93), 6: (2834.00, 3107.91), 7: (5530.00, 3396.59), 8: (980.00, 3647.53),
    9: (2080.00, 4561.59),
}

# One Elm waivers slide
ONE_ELM_WAIVERS = [
    ('O05', 'Studio', 'Patricia Dos Tavares', 1200.00), ('O13', '1 Bed', 'Matthew Ayensu', 4200.00),
    ('O25', 'Studio', 'Abel Kusi', 3500.00), ('O35', 'Studio', 'Emmanuel Opoku', 3500.00),
    ('O43', '1 Bed', 'Desmond Ernest & Aba Quaye', 4200.00), ('O83', '1 Bed', 'Sylvestor Yeboah', 1500.00),
    ('O44', '1 Bed', 'Ernest & Shirley Akwaboah', 750.00), ('O54', '1 Bed', 'Abena Agyenim', 1500.00),
]

PROPERTIES = ['The Essence', '233 Boulevard', 'Legacy Square', 'One Elm']

# Administration & Operations slide, October 2026, GHS:
# category xml id -> (Essence, 233 Boulevard, Legacy Square, One Elm)
ADMIN_OPS = {
    'electricity': (35000.00, 10000.00, 1000.00, 20000.00),
    'water_treatment': (500.00, 800.00, 0, 1020.00),
    'water_bill': (0, 70.00, 2156.77, 0),
    'generator': (0, 0, 0, 14168.00),
    'pool_cleaning': (925.00, 400.00, 580.00, 660.00),
    'paint_external': (0, 640.00, 0, 1145.00),
    'lift': (0, 6882.00, 3622.00, 0),
    'cleaning_waste': (6850.00, 4170.00, 2500.00, 7355.00),
    'repairs': (14550.00, 36765.00, 900.00, 750.00),
    'other_general': (4675.00, 3701.00, 443.00, 9431.00),
    'labour': (0, 150.00, 0, 0),
    'salaries': (45743.09, 37122.13, 12702.82, 32086.18),
    'allowances': (4000.00, 5000.00, 0, 5500.00),
}
# split equally across the four properties via Shared Expenses (4,659.26 and 875.00 each)
SHARED = [('general_salary', 'General staff salary - October 2026', 18637.04),
          ('general_allowance', 'General staff allowance - October 2026', 3500.00)]


def _setup_currencies(env, company):
    usd, ghs = env.ref('base.USD'), env.ref('base.GHS')
    (usd | ghs).write({'active': True})
    if company.currency_id != ghs:
        try:
            with env.cr.savepoint():
                company.currency_id = ghs
        except Exception as e:  # e.g. accounting entries already exist
            _logger.info('CAM sample data: company currency left as %s (%s)', company.currency_id.name, e)
    Rate = env['res.currency.rate']
    if company.currency_id == ghs:
        if not Rate.search_count([('currency_id', '=', usd.id), ('company_id', '=', company.id)]):
            Rate.create({'currency_id': usd.id, 'name': date(2025, 12, 1), 'rate': 1.0 / RATE,
                         'company_id': company.id})
    elif not Rate.search_count([('currency_id', '=', ghs.id), ('company_id', '=', company.id)]):
        # company currency kept (normally USD): 1 USD = 12 GHS
        Rate.create({'currency_id': ghs.id, 'name': date(2025, 12, 1), 'rate': RATE, 'company_id': company.id})
    company.next_currency_id = usd
    return usd, ghs


def _owner(env, cache, name):
    if name not in cache:
        cache[name] = env['res.partner'].create({'name': name, 'is_property_owner': True})
    return cache[name]


def _pay(env, room, amount, day):
    if amount <= 0:
        return
    pay = env['next.cam.payment'].create({
        'room_id': room.id, 'amount': amount, 'date': day,
        'payment_method': 'bank', 'reference': 'SAMPLE-%s-%s' % (room.name, day.strftime('%m%d')),
    })
    pay.action_post()


def _expense(env, prop, category, amount, day, ghs, description=None):
    if not amount:
        return
    env['next.room.expense'].create({
        'scope': 'property', 'property_id': prop.id, 'category_id': category.id,
        'amount': amount, 'currency_id': ghs.id, 'date': day,
        'period_month': str(day.month), 'period_year': str(day.year),
        'description': description or category.name, 'include_in_cam': True,
    })


def post_init_hook(env):
    env = env(context=dict(env.context, tracking_disable=True, mail_create_nolog=True, mail_notrack=True))
    if env['next.property'].search_count([('name', 'in', PROPERTIES)]):
        _logger.info('CAM sample data: properties already exist, nothing loaded.')
        return
    company = env.company
    usd, ghs = _setup_currencies(env, company)
    owners = {}
    Prop, RoomType, Room = env['next.property'], env['next.room.type'], env['next.room']
    Charge, Period = env['next.cam.charge'], env['next.cam.period']
    props = {}
    for name in PROPERTIES:
        props[name] = Prop.create({'name': name, 'currency_id': usd.id, 'cam_enabled': True,
                                   'cam_currency_id': usd.id, 'company_id': company.id})

    def make_types(prop, fees):
        return {n: RoomType.create({'name': n, 'property_id': prop.id, 'list_price': 0.0, 'cam_fee': fee})
                for n, fee in fees.items()}

    def make_room(prop, types, name, type_name, owner_name, fee=None):
        vals = {'name': name, 'property_id': prop.id, 'room_type_id': types[type_name].id,
                'owner_id': _owner(env, owners, owner_name).id}
        if fee and fee != types[type_name].cam_fee:
            vals['cam_fee_override'] = fee
        return Room.create(vals)

    # ---------------- Legacy Square: unit by unit -----------------
    legacy = props['Legacy Square']
    lt = make_types(legacy, LEGACY_TYPES)
    legacy_rooms = {u[0]: make_room(legacy, lt, u[0], u[1], u[2], u[3]) for u in LEGACY}

    # Jan-Sep payments: each month's total from the YTD slide, paid in
    # chunks of up to two months' fee - first by the apartments that must
    # have paid during the year to end September on the slide's balance
    # (so no opening balance comes out as a credit), then by everyone in turn.
    hist_payments = {u[0]: [] for u in LEGACY}
    order = [u[0] for u in LEGACY]
    fees = {u[0]: u[3] for u in LEGACY}
    need = {u[0]: max(0.0, 9 * u[3] - u[4]) for u in LEGACY}
    idx = 0
    for month in range(1, 10):
        remaining = LEGACY_HISTORY[month][0]
        while remaining > 0.004:
            needy = [u for u in order if need[u] > 0.004]
            if needy:
                unit = needy[0]
                amt = round(min(remaining, fees[unit] * 2, need[unit]), 2)
                need[unit] = round(need[unit] - amt, 2)
            else:
                unit = order[idx % len(order)]
                idx += 1
                amt = round(min(remaining, fees[unit] * 2), 2)
            hist_payments[unit].append((date(2026, month, 15), amt))
            remaining = round(remaining - amt, 2)
    # Opening balance at 31 Dec 2025 chosen so each unit owes exactly the
    # slide's "amount owing in Sept" at the end of September.
    for unit, _t, _o, fee, owing_sept, _p, _c in LEGACY:
        paid = sum(a for _d, a in hist_payments[unit])
        opening = round(owing_sept - 9 * fee + paid, 2)
        if opening:
            Charge.create({'charge_type': 'opening', 'date': date(2025, 12, 31),
                           'room_id': legacy_rooms[unit].id, 'amount': opening,
                           'description': 'Balance brought forward (sample)'})
    other_general = env.ref('next_owner_portal.expense_category_other_general')
    for month in range(1, 10):
        period = Period.create({'date_from': date(2026, month, 1), 'exchange_rate': RATE,
                                'cam_currency_id': usd.id, 'property_ids': [(6, 0, legacy.ids)]})
        period.action_generate_charges()
        for unit in order:
            for d, a in hist_payments[unit]:
                if d.month == month:
                    _pay(env, legacy_rooms[unit], a, d)
        _expense(env, legacy, other_general, round(LEGACY_HISTORY[month][1] * RATE, 2), date(2026, month, 28), ghs,
                 'Operating costs %s 2026 (sample summary)' % period.name.split()[0])
        period.action_close()

    # ---------------- The Essence -----------------
    essence = props['The Essence']
    et = make_types(essence, {'Two Bed': 255})
    e_rooms = [make_room(essence, et, 'E%02d' % i, 'Two Bed', 'Homeowner E%02d (sample)' % i) for i in range(1, 26)]
    for r in e_rooms[:5]:
        Charge.create({'charge_type': 'opening', 'date': date(2026, 9, 30), 'room_id': r.id, 'amount': 1490})
    for r in e_rooms[22:]:
        Charge.create({'charge_type': 'opening', 'date': date(2026, 9, 30), 'room_id': r.id, 'amount': 765})

    # ---------------- 233 Boulevard -----------------
    boulevard = props['233 Boulevard']
    bt = make_types(boulevard, {'Apartment': 290})
    b_rooms = [make_room(boulevard, bt, 'B%02d' % i, 'Apartment', 'Homeowner B%02d (sample)' % i) for i in range(1, 16)]
    for r in b_rooms[:4]:
        Charge.create({'charge_type': 'opening', 'date': date(2026, 9, 30), 'room_id': r.id, 'amount': 1141})
    for r in b_rooms[13:]:
        Charge.create({'charge_type': 'opening', 'date': date(2026, 9, 30), 'room_id': r.id, 'amount': 580})

    # ---------------- One Elm -----------------
    one_elm = props['One Elm']
    ot = make_types(one_elm, {'Studio': 200, '1 Bed': 240})
    o_payers = [make_room(one_elm, ot, 'O%02d' % i, '1 Bed', 'Homeowner O%02d (sample)' % i) for i in (1, 2, 3, 6, 7, 8, 9)]
    o_waived = {}
    for unit, typ, owner, waived in ONE_ELM_WAIVERS:
        room = make_room(one_elm, ot, unit, typ, owner)
        o_waived[unit] = (room, waived)
        Charge.create({'charge_type': 'opening', 'date': date(2026, 9, 30), 'room_id': room.id,
                       'amount': waived + 2 * ot[typ].cam_fee, 'description': 'Arrears brought forward (sample)'})

    # ---------------- October 2026 -----------------
    october = Period.create({'date_from': date(2026, 10, 1), 'exchange_rate': RATE, 'cam_currency_id': usd.id,
                             'property_ids': [(6, 0, [p.id for p in props.values()])]})
    october.action_generate_charges()
    oct15 = date(2026, 10, 15)
    for unit, _t, _o, _f, _s, paid, _c in LEGACY:
        _pay(env, legacy_rooms[unit], paid, oct15)
    for r in e_rooms[:5]:
        _pay(env, r, 1745, oct15)            # 255 for October + 1,490 arrears
    for r in e_rooms[5:22]:
        _pay(env, r, 255, oct15)
    for r in b_rooms[:4]:
        _pay(env, r, 1431, oct15)            # 290 + 1,141 arrears
    _pay(env, b_rooms[4], 1566, oct15)        # 290 + 1,276 in advance
    for r in b_rooms[5:13]:
        _pay(env, r, 290, oct15)
    for r in o_payers[:-1]:
        _pay(env, r, 240, oct15)
    _pay(env, o_payers[-1], 240 + 9790.70, oct15)  # 9,790.70 paid in advance
    for unit, (room, amount) in o_waived.items():
        w = env['next.cam.waiver'].create({'room_id': room.id, 'amount': amount, 'date': date(2026, 10, 31),
                                           'reason': 'CAM fees waived off by management (sample)'})
        w.action_approve()
    # comments on the October statements, as on the defaulters slide
    for line in october.charge_ids:
        for unit, _t, _o, _f, _s, _p, comment in LEGACY:
            if line.room_id == legacy_rooms[unit]:
                line.comment = comment

    # October expenses (Administration & Operations slide, GHS)
    for xid, amounts in ADMIN_OPS.items():
        cat = env.ref('next_owner_portal.expense_category_%s' % xid)
        for prop_name, amount in zip(PROPERTIES, amounts):
            _expense(env, props[prop_name], cat, amount, date(2026, 10, 28), ghs)
    for xid, label, total in SHARED:
        shared = env['next.cam.shared.expense'].create({
            'name': label, 'date': date(2026, 10, 31), 'period_month': '10', 'period_year': '2026',
            'category_id': env.ref('next_owner_portal.expense_category_%s' % xid).id,
            'currency_id': ghs.id, 'amount_total': total, 'company_id': company.id,
            'property_ids': [(6, 0, [p.id for p in props.values()])],
        })
        shared.action_allocate()
    _logger.info('CAM sample data loaded: %s apartments, October 2026 open.', Room.search_count(
        [('property_id', 'in', [p.id for p in props.values()])]))

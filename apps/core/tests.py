import json
from datetime import time, timedelta
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.utils import timezone

from apps.core.base_data import ensure_base
from apps.core.models import Config, Staff
from apps.crm.models import Coupon, Customer
from apps.finance.models import Deposit
from apps.menu.models import Category, Modifier, ModifierGroup, Product, Promotion, Station
from apps.purchasing.models import Bill, PurchaseOrder, Supplier
from apps.salon.models import Booking, Line, Order, Register, Room, Table
from apps.sales.models import CashSession, Sale, TipPayout
from apps.sales.services import clean_rut, split
from apps.stock.models import Ingredient, Lot, Movement, RecipeLine, Warehouse
from apps.stock.services import move, refresh_availability
from apps.team.models import Checklist, ChecklistRun, Shift


class Base(TestCase):
    def setUp(self):
        cache.clear()
        ensure_base()
        Checklist.objects.update(required=False)
        CashSession.objects.create()  # sin caja abierta no se puede comandar
        self.clients = {role: self.person(role) for role in ('ADMIN', 'GARZON', 'COCINA', 'CAJA', 'BODEGA')}
        store = Warehouse.objects.first()
        self.meat = self.item('Lomo', store, 10, 2000)
        self.tomato = self.item('Tomate', store, 2, 5000)
        self.sauce = Ingredient.objects.create(name='Salsa', warehouse=store, is_prep=True, yield_qty=1000)
        RecipeLine.objects.create(prep=self.sauce, ingredient=self.tomato, quantity=1250)
        cat, hot, bar = Category.objects.create(name='Fondos'), Station.objects.first(), Station.objects.get(name='Barra')
        self.steak = Product.objects.create(name='Bistec', price=10000, category=cat, station=hot, cook_minutes=20)
        RecipeLine.objects.create(product=self.steak, ingredient=self.meat, quantity=200)
        RecipeLine.objects.create(product=self.steak, ingredient=self.sauce, quantity=100)
        self.beer = Product.objects.create(name='Cerveza', price=3001, category=Category.objects.create(name='Bar'), station=bar, course=0, cook_minutes=1)
        self.table = Table.objects.create(room=Room.objects.create(name='Salón'), number='1')
        self.other = Table.objects.create(room=self.table.room, number='2', seats=6)

    def item(self, name, store, cost, stock):
        i = Ingredient.objects.create(name=name, warehouse=store, cost=cost)
        move(i, Movement.INITIAL, stock)
        return i

    def person(self, role):
        user = User.objects.create_user(role.lower(), password='x-local-pass', first_name=role.title())
        staff = Staff(user=user, role=role, hourly_cost=5000)
        staff.set_pin('4321')
        staff.save()
        client = Client()
        client.force_login(user)
        return client

    def post(self, url, data=None, role='ADMIN', status=200):
        r = self.clients[role].post(f'/api/{url}', json.dumps(data or {}), content_type='application/json')
        self.assertEqual(r.status_code, status, r.content.decode())
        return r.json()

    def get(self, url, role='ADMIN', status=200):
        r = self.clients[role].get(f'/api/{url}')
        self.assertEqual(r.status_code, status, r.content.decode())
        return r.json()

    def send(self, items, key='k1', table=None, role='GARZON', status=200, **extra):
        items = [{'product': p.pk, 'qty': q, **(rest[0] if rest else {})} for p, q, *rest in items]
        return self.post('orders/send', {'table': (table or self.table).pk, 'items': items, 'key': key, 'guests': 2, **extra}, role, status)

    def open_cash(self, opening=0):
        CashSession.objects.all().delete()
        self.post('cash', {'action': 'open', 'opening': opening}, 'CAJA')

    def pay(self, order, total, key='p1', role='GARZON', status=200, method='debit', **extra):
        return self.post(f'orders/{order}/checkout', {'key': key, 'payments': [{'method': method, 'amount': total}] if isinstance(total, int) else total, **extra}, role, status)


class OrderFlow(Base):
    def test_send_opens_table_and_is_idempotent(self):
        first = self.send([(self.steak, 2), (self.beer, 1)])
        again = self.send([(self.steak, 2), (self.beer, 1)])
        self.assertEqual(first['id'], again['id'])
        self.assertEqual(again['net'], 23001)
        self.assertEqual(Line.objects.count(), 2)

    def test_modifiers_validated_and_priced(self):
        group = ModifierGroup.objects.create(name='Término', min_choices=1)
        a, b = (Modifier.objects.create(group=group, name=n, price=p) for n, p in (('A punto', 0), ('Premium', 500)))
        self.steak.groups.add(group)
        self.assertIn('Término', self.send([(self.steak, 1)], status=400)['error'])
        self.send([(self.steak, 1, {'mods': [a.pk, b.pk]})], status=400)
        self.assertFalse(Order.objects.exists())  # el error revierte la apertura de la mesa
        self.assertEqual(self.send([(self.steak, 1, {'mods': [b.pk], 'note': 'sin sal'})])['net'], 10500)

    def test_courses_hold_and_fire(self):
        dessert = Product.objects.create(name='Flan', price=100, category=self.steak.category, station=self.steak.station, course=3)
        order = self.send([(self.beer, 1), (self.steak, 1), (dessert, 1)], hold=True)
        self.assertEqual({l['name']: l['held'] for l in order['lines']}, {'Cerveza': False, 'Bistec': False, 'Flan': True})
        self.assertEqual(sum(len(t['lines']) for t in self.get('kitchen', 'COCINA')['tickets']), 2)
        self.post(f'orders/{order["id"]}/fire', role='GARZON')
        self.assertEqual(sum(len(t['lines']) for t in self.get('kitchen', 'COCINA')['tickets']), 3)

    def test_kitchen_sync_delays_fast_dishes(self):
        quick = Product.objects.create(name='Arroz', price=100, category=self.steak.category, station=self.steak.station, cook_minutes=5)
        self.send([(self.steak, 1), (quick, 1)])
        lines = {l['name']: l for l in self.get('kitchen', 'COCINA')['tickets'][0]['lines']}
        from datetime import datetime
        gap = datetime.fromisoformat(lines['Arroz']['start_at']) - datetime.fromisoformat(lines['Bistec']['start_at'])
        self.assertEqual(gap, timedelta(minutes=15))

    def test_waiter_voids_own_mistake_but_not_after_cooking(self):
        order = self.send([(self.steak, 2)])
        line = order['lines'][0]['id']
        self.post(f'lines/{line}/void', {'qty': 1, 'reason': 'Error'}, 'GARZON')
        self.post('kitchen/advance', {'lines': [line], 'status': 'cooking'}, 'COCINA')
        self.post(f'lines/{line}/void', {'reason': 'Error'}, 'GARZON', 403)
        self.post(f'lines/{line}/void', {'reason': 'Cliente se arrepintió'})
        self.assertEqual(Line.objects.get(pk=line).status, 'void')

    def test_two_tables_cannot_share_and_move_works(self):
        order = self.send([(self.beer, 1)])
        self.send([(self.beer, 1)], 'k2', self.other)
        self.post(f'orders/{order["id"]}/move', {'table': self.other.pk}, 'GARZON', 400)

    def test_release_requires_paid(self):
        order = self.send([(self.beer, 1)])
        self.post(f'orders/{order["id"]}/release', role='GARZON', status=400)


class StockFlow(Base):
    def test_exact_consumption_multilevel_once(self):
        order = self.send([(self.steak, 2)])
        line = order['lines'][0]['id']
        self.post('kitchen/advance', {'lines': [line], 'status': 'ready'}, 'COCINA')
        self.meat.refresh_from_db(), self.tomato.refresh_from_db()
        self.assertEqual((self.meat.stock, self.tomato.stock), (D(1600), D(4750)))  # 200 g de salsa = 250 g de tomate
        self.post('kitchen/undo', {'lines': [line]}, 'COCINA')
        self.post('kitchen/advance', {'lines': [line], 'status': 'ready'}, 'COCINA')
        self.meat.refresh_from_db()
        self.assertEqual(self.meat.stock, D(1600))

    def test_prep_stock_used_first_and_production(self):
        self.post('stock/productions', {'prep': self.sauce.pk, 'quantity': 150, 'due': str(timezone.localdate())}, 'COCINA')
        pk = self.get('stock/productions', 'COCINA')['rows'][0]['id']
        self.post(f'stock/productions/{pk}', {}, 'COCINA')
        self.tomato.refresh_from_db()
        self.assertEqual(self.tomato.stock, D('4812.5'))
        order = self.send([(self.steak, 2)])
        self.post('kitchen/advance', {'lines': [order['lines'][0]['id']], 'status': 'ready'}, 'COCINA')
        self.sauce.refresh_from_db(), self.tomato.refresh_from_db()
        self.assertEqual((self.sauce.stock, self.tomato.stock), (0, D(4750)))

    def test_out_of_stock_disables_product_and_blocks_oversell(self):
        self.send([(self.steak, 11)], status=400)
        self.send([(self.steak, 10)])  # reserva todo el lomo aunque aún no se descuente
        self.steak.refresh_from_db()
        self.assertTrue(self.steak.stock_out)
        names = [p['name'] for p in Client().get('/carta/estado').json()['products']]
        self.assertEqual(names, ['Cerveza'])

    def test_modifier_changes_consumption(self):
        group = ModifierGroup.objects.create(name='Extra')
        extra = Modifier.objects.create(group=group, name='Doble carne', price=3000, ingredient=self.meat, quantity=200)
        self.steak.groups.add(group)
        order = self.send([(self.steak, 1, {'mods': [extra.pk]})])
        self.post('kitchen/advance', {'lines': [order['lines'][0]['id']], 'status': 'ready'}, 'COCINA')
        self.meat.refresh_from_db()
        self.assertEqual(self.meat.stock, D(1600))

    def test_void_after_cooking_becomes_waste(self):
        order = self.send([(self.steak, 1)])
        line = order['lines'][0]['id']
        self.post('kitchen/advance', {'lines': [line], 'status': 'ready'}, 'COCINA')
        self.post(f'lines/{line}/void', {'reason': 'Quemado'})
        self.assertEqual(self.get('stock/waste')['total'], 200 * 10 + 125 * 2)

    def test_fefo(self):
        today = timezone.localdate()
        late = Lot.objects.create(ingredient=self.meat, quantity=100, expires=today + timedelta(days=9))
        soon = Lot.objects.create(ingredient=self.meat, quantity=100, expires=today + timedelta(days=1))
        move(self.meat, Movement.WASTE, -150)
        late.refresh_from_db(), soon.refresh_from_db()
        self.assertEqual((soon.quantity, late.quantity), (0, 50))

    def test_recipe_cycle_rejected(self):
        r = self.post(f'recipe/prep/{self.sauce.pk}', {'rows': [{'ingredient': self.sauce.pk, 'quantity': 1}]}, status=400)
        self.assertIn('sí misma', r['error'])
        self.assertEqual(self.sauce.recipe.count(), 1)

    def test_blind_count(self):
        pk = self.post('stock/counts', {'warehouse': self.meat.warehouse_id}, 'COCINA')['id']
        data = self.get(f'stock/counts/{pk}', 'COCINA')
        self.assertTrue(all(l['expected'] is None for l in data['lines']))
        line = next(l for l in data['lines'] if l['name'] == 'Lomo')
        self.post(f'stock/counts/{pk}', {'lines': [{'id': line['id'], 'counted': 1900}]}, 'COCINA')
        self.post(f'stock/counts/{pk}', {'close': True}, 'COCINA', 403)
        self.post(f'stock/counts/{pk}', {'close': True}, 'BODEGA')
        self.meat.refresh_from_db()
        self.assertEqual(self.meat.stock, 1900)

    def test_count_values_preparations_by_recipe(self):
        from apps.stock.services import Kitchen
        pk = self.post('stock/counts', {'warehouse': self.sauce.warehouse_id}, 'BODEGA')['id']
        line = next(l for l in self.get(f'stock/counts/{pk}', 'BODEGA')['lines'] if l['name'] == 'Salsa')
        self.sauce.refresh_from_db()
        counted = self.sauce.stock + 500
        self.post(f'stock/counts/{pk}', {'lines': [{'id': line['id'], 'counted': str(counted)}]}, 'BODEGA')
        out = self.post(f'stock/counts/{pk}', {'close': True}, 'BODEGA')
        value = round(500 * Kitchen().unit_cost(self.sauce.pk))
        self.assertGreater(value, 0)
        self.assertEqual(next(l for l in out['lines'] if l['name'] == 'Salsa')['value'], value)


class Checkout(Base):
    def setUp(self):
        super().setUp()
        self.open_cash(10000)

    def test_equal_split_adds_up_exactly(self):
        order = self.send([(self.beer, 1), (self.steak, 1)])  # 13.001
        paid = 0
        for left in (3, 2, 1):
            due = self.get('salon', 'GARZON')['orders'][0]['due']
            amount = (2 * due + left) // (2 * left)
            result = self.pay(order['id'], amount, f'p{left}', mode='equal', parts=left)
            paid += amount
        self.assertTrue(result['closed'])
        self.assertEqual((paid, sum(s.total for s in Sale.objects.all())), (13001, 13001))
        self.table.refresh_from_db()
        self.assertTrue(self.table.cleaning)

    def test_items_split_mixed_payment_tip(self):
        order = self.send([(self.steak, 2), (self.beer, 1)])
        steak = next(l for l in order['lines'] if l['name'] == 'Bistec')['id']
        r = self.pay(order['id'], [{'method': 'cash', 'amount': 5000}, {'method': 'credit', 'amount': 6000}], mode='items', items=[{'line': steak, 'qty': 1}], tip=1000)
        self.assertEqual((r['closed'], r['order']['due']), (False, 13001))
        self.pay(order['id'], 1, 'p2', status=400)
        self.assertTrue(self.pay(order['id'], 13001, 'p3')['closed'])

    def test_repeat_key_does_not_charge_twice(self):
        order = self.send([(self.beer, 1)])
        self.assertEqual(self.pay(order['id'], 3001)['sale'], self.pay(order['id'], 3001)['sale'])
        self.assertEqual(Sale.objects.count(), 1)

    def test_loyalty_coupon_points(self):
        customer = Customer.objects.create(name='Ana', phone='56911111111', points=500)
        Coupon.objects.create(code='DIEZ', value=10, customer=customer)
        order = self.send([(self.steak, 1)])
        self.pay(order['id'], 9000, coupon='DIEZ', status=400)
        self.post(f'orders/{order["id"]}/customer', {'phone': '911111111'}, 'GARZON')
        r = self.pay(order['id'], 8500, coupon='DIEZ', points=500)
        customer.refresh_from_db()
        self.assertEqual((r['earned'], customer.points), (255, 255))
        self.post(f'sales/{r["sale"]}/void', {'reason': 'Error'})
        customer.refresh_from_db()
        self.assertEqual((customer.points, Coupon.objects.get().uses), (500, 0))

    def test_partial_void_restores_balance(self):
        order = self.send([(self.steak, 2)])
        sale = self.pay(order['id'], 10000, mode='items', items=[{'line': order['lines'][0]['id'], 'qty': 1}])['sale']
        self.post(f'sales/{sale}/void', {'reason': 'Tarjeta equivocada'})
        self.assertEqual(self.get('salon')['orders'][0]['due'], 20000)

    def test_two_for_one(self):
        now = timezone.localtime()
        promo = Promotion.objects.create(name='HH', kind='2x1', days=[now.weekday()])
        promo.categories.add(self.beer.category)
        self.assertEqual(self.send([(self.beer, 3), (self.steak, 1)])['net'], 16002)

    def test_combo_and_percent(self):
        combo = Promotion.objects.create(name='Menú', kind='combo', value=11000)
        combo.products.add(self.beer, self.steak)
        self.assertEqual(self.send([(self.beer, 2), (self.steak, 1)])['net'], 14001)
        Promotion.objects.create(name='Todo', kind='percent', value=50)
        self.assertEqual(self.send([(self.steak, 1)], 'k9', self.other)['net'], 5000)

    def test_promotion_crossing_midnight(self):
        p = Promotion(kind='percent', days=[4], start=time(22), end=time(2))
        at = lambda d, h: timezone.localtime().replace(year=2026, month=12, day=d, hour=h, minute=0)
        self.assertEqual([p.live(at(25, 23), ''), p.live(at(26, 1), ''), p.live(at(25, 1), ''), p.live(at(26, 3), '')], [True, True, False, False])

    def test_blind_close_and_tips(self):
        Shift.objects.create(user=User.objects.get(username='cocina'), start=timezone.now() - timedelta(hours=3), end=timezone.now() + timedelta(hours=3))
        order = self.send([(self.steak, 1)])
        self.assertNotIn('expected', json.dumps(self.get('cash', 'CAJA')))
        self.post('cash', {'action': 'close', 'counted': 1}, 'CAJA', 400)
        self.pay(order['id'], 11001, method='cash', tip=1001)
        self.post('cash', {'action': 'move', 'kind': 'petty', 'amount': 2000, 'note': 'Hielo'}, 'CAJA')
        self.assertIsNone(self.post('cash', {'action': 'close', 'counted': 19000}, 'CAJA')['history'][0]['expected'])
        session = CashSession.objects.get()
        self.assertEqual((session.expected, session.counted), (19001, 19000))
        self.assertEqual(sum(t.amount for t in TipPayout.objects.all()), 1001)
        self.assertEqual({t.pool: t.amount for t in TipPayout.objects.all()}, {'floor': 701, 'back': 300})

    def test_required_checklist_blocks_close(self):
        Checklist.objects.filter(name='Cierre de cocina').update(required=True)
        self.assertIn('Cierre de cocina', self.post('cash', {'action': 'close', 'counted': 0}, 'CAJA', 400)['error'])

    def sign(self, moment, role='COCINA'):
        for row in [c for c in self.get('team/checklists', role)['rows'] if c['moment'] == moment]:
            self.post('team/checklists', {'id': row['id'], 'answers': [(i['min'] + i['max']) / 2 if i['type'] == 'temp' else True for i in row['items']]}, role)

    def test_day_needs_its_lists(self):
        """Sin listas de apertura no se abre ni se comanda; sin las de cierre no se cierra; cada jornada pide las suyas."""
        Checklist.objects.update(required=True)
        CashSession.objects.all().delete()
        opening, closing = {'action': 'open', 'opening': 0}, {'action': 'close', 'counted': 0}
        self.assertIn('Apertura de cocina', self.post('cash', opening, 'CAJA', 400)['error'])
        self.send([(self.beer, 1)], status=400)
        row = next(c for c in self.get('team/checklists')['rows'] if c['moment'] == 'close')
        self.post('team/checklists', {'id': row['id'], 'answers': [3, -20, True, True, True]}, status=400)  # con el local cerrado no se firma el cierre
        self.assertEqual({c['done'] for c in self.get('salon')['shift']['lists']}, {False})
        self.sign('open')
        self.sign('open')  # corregir una firma no la duplica
        self.assertEqual(ChecklistRun.objects.count(), 2)
        self.post('cash', opening, 'CAJA')
        order = self.send([(self.beer, 1)])
        self.pay(order['id'], 3001)
        self.assertIn('Cierre de cocina', self.post('cash', closing, 'CAJA', 400)['error'])
        self.sign('close')
        self.post('cash', closing, 'CAJA')
        first = CashSession.objects.get()
        self.assertEqual([r['moment'] for r in self.get(f'cash/{first.pk}')['lists']], ['open', 'open', 'close', 'close'])
        self.post('cash', opening, 'CAJA', 400)  # el mismo día, otra jornada
        self.sign('open')
        self.post('cash', opening, 'CAJA')
        self.post('cash', closing, 'CAJA', 400)
        self.assertEqual(ChecklistRun.objects.count(), 6)

    def test_second_register_shares_the_day(self):
        Checklist.objects.update(required=True)
        CashSession.objects.all().delete()
        extra = Register.objects.create(name='Tienda')
        self.sign('open')
        for r in (Register.main(), extra):
            self.post('cash', {'action': 'open', 'opening': 0, 'register': r.pk}, 'CAJA')
        self.post('cash', {'action': 'close', 'counted': 0, 'register': extra.pk}, 'CAJA')  # el local sigue abierto
        self.post('cash', {'action': 'close', 'counted': 0, 'register': Register.main().pk}, 'CAJA', 400)
        self.sign('close')
        self.post('cash', {'action': 'close', 'counted': 0, 'register': Register.main().pk}, 'CAJA')

    def test_forgotten_day_blocks_new_orders(self):
        """Pasada la medianoche se sigue atendiendo; a la mañana siguiente solo se puede cobrar y cerrar."""
        order = self.send([(self.beer, 1)])
        Checklist.objects.update(required=True)
        today = timezone.localtime().replace(minute=0, second=0, microsecond=0)
        CashSession.objects.update(opened_at=today.replace(hour=20) - timedelta(days=1))
        with patch('django.utils.timezone.now', return_value=today.replace(hour=1)):
            self.assertTrue(self.get('salon')['cash_open'])
            self.send([(self.beer, 1)], 'k2')
            self.sign('close')
        with patch('django.utils.timezone.now', return_value=today.replace(hour=10)):
            state = self.get('salon')
            self.assertEqual((state['cash_open'], state['shift']['overdue']), (False, True))
            self.assertIn('jornada anterior', self.send([(self.beer, 1)], 'k3', status=400)['error'])
            self.send([(self.beer, 1)], 'k4', table=self.other, status=400)
            self.pay(order['id'], 6002)
            self.post('cash', {'action': 'close', 'counted': 0}, 'CAJA')  # firmadas a la 1, valen para esta jornada
            self.assertFalse(self.get('salon')['shift']['overdue'])
            self.post('cash', {'action': 'open', 'opening': 0}, 'CAJA', 400)

    def test_rut_and_split(self):
        self.assertEqual(clean_rut('76.086.428-5'), '76086428-5')
        with self.assertRaises(ValueError):
            clean_rut('76.086.428-1')
        self.assertEqual(sum(split(1000, [1, 1, 1])), 1000)


class CustomerFlow(Base):
    def test_qr_order_needs_confirmation(self):
        public = Client()
        body = json.dumps({'items': [{'product': self.beer.pk, 'qty': 1}]})
        url = f'/m/{self.table.token}/order'
        self.assertEqual(public.post(url, body, content_type='application/json').status_code, 400)
        order = self.post('orders/open', {'table': self.table.pk, 'guests': 2}, 'GARZON')
        self.assertEqual(public.post(url, body, content_type='application/json').status_code, 200)
        self.assertEqual(self.get('kitchen', 'COCINA')['tickets'], [])
        done = self.post(f'orders/{order["id"]}/accept', role='GARZON')
        self.assertEqual((done['net'], done['call']), (3001, ''))

    def test_bill_pdf_loyalty_and_survey(self):
        self.open_cash()
        order = self.send([(self.steak, 1)])
        public, base = Client(), f'/c/{order["token"]}'
        self.assertEqual(public.get(f'{base}/').status_code, 200)
        pdf = public.get(f'{base}/cuenta.pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF-1.4'))
        go = lambda action, data: public.post(f'{base}/{action}', json.dumps(data), content_type='application/json')
        self.assertEqual(go('pay', {'method': 'card', 'tip': 10}).status_code, 400)  # ya no existe «prepara tu pago»
        bill = public.get(f'{base}/estado').json()
        self.assertEqual((bill['due'], bill['tip'], bill['total'], bill['waiter'], bill['guests']), (10000, 1000, 11000, 'Garzon', 2))
        self.pay(order['id'], 10000)
        self.assertTrue(go('join', {'phone': '987654321'}).json()['unknown'])  # no existe: se le ofrece registrarse
        self.assertEqual(Customer.objects.count(), 0)
        new = {'phone': '987654321', 'name': 'Luz Soto', 'birthday': '1990-05-04', 'email': 'luz@example.com', 'marketing': True}
        self.assertEqual(go('register', {**new, 'email': 'mala'}).status_code, 400)
        self.assertEqual(go('register', {**new, 'birthday': '2090-01-01'}).status_code, 400)
        out = go('register', new).json()
        self.assertEqual((out['earned'], out['member']['name'], out['member']['points']), (300, 'Luz', 300))
        go('join', {'phone': '987654321'})
        self.assertEqual(go('join', {'phone': '911112222'}).status_code, 400)
        go('register', {'phone': '987654321', 'name': 'Otra'})  # desde el QR no se cambian datos ya registrados
        c = Customer.objects.get()
        self.assertEqual((c.name, c.marketing, c.email, str(c.birthday)), ('Luz Soto', True, 'luz@example.com', '1990-05-04'))
        self.assertEqual(Customer.objects.get().points, 300)
        self.assertTrue(go('survey', {'rating': 2, 'comment': 'Frío'}).json()['survey'])
        self.assertEqual(go('survey', {'rating': 5}).status_code, 400)
        Order.objects.update(closed_at=timezone.now() - timedelta(days=2))
        self.assertEqual(public.get(f'{base}/').status_code, 404)

    def test_public_data_hides_internal_fields(self):
        product = Client().get('/carta/estado').json()['products'][0]
        self.assertFalse({'bonus', 'cost', 'margin'} & set(product))

    def test_booking_assigns_best_table_and_noshow(self):
        at = (timezone.localtime() + timedelta(hours=5)).isoformat()
        one = self.post('bookings', {'name': 'Eva', 'party': 3, 'at': at, 'phone': '911112222'}, 'CAJA')
        two = self.post('bookings', {'name': 'Leo', 'party': 3, 'at': at}, 'CAJA')
        self.assertEqual((one['table'], two['table']), (self.table.pk, self.other.pk))
        self.post(f'bookings/{one["id"]}/noshow', role='CAJA')
        self.assertEqual(Booking.objects.filter(status='noshow').count(), 1)


class Management(Base):
    def test_permissions(self):
        self.get('finance/pnl', 'GARZON', 403)
        self.get('staff', 'CAJA', 403)
        self.post('crud/product', {'name': 'X'}, 'GARZON', 403)
        self.assertEqual(Client().get('/api/salon').status_code, 401)

    def test_pin_lockout(self):
        user = User.objects.get(username='cocina').pk
        for _ in range(5):
            self.post('switch', {'user': user, 'pin': '0000'}, 'CAJA', 400)
        self.assertIn('Demasiados', self.post('switch', {'user': user, 'pin': '4321'}, 'CAJA', 400)['error'])

    def test_purchase_cycle(self):
        s = Supplier.objects.create(name='Proveedor')
        Ingredient.objects.filter(pk=self.meat.pk).update(min_stock=9000, supplier=s, pack_qty=1000)
        group = self.get('purchasing/suggestions', 'BODEGA')['rows'][0]
        self.assertEqual((group['supplier'], group['lines'][0]['packs']), (s.pk, 7))
        po = self.post('purchasing/orders', {'supplier': s.pk, 'lines': [{'ingredient': self.meat.pk, 'packs': 7, 'price': 20000}]}, 'BODEGA')['id']
        self.assertEqual(self.get('purchasing/suggestions', 'BODEGA')['rows'], [])
        line = PurchaseOrder.objects.get(pk=po).lines.get().pk
        self.post(f'purchasing/orders/{po}/receive', {'lines': [{'id': line, 'received': 2, 'price': 20000}], 'number': '77', 'invoice_total': 47600}, 'BODEGA')
        self.meat.refresh_from_db()
        self.assertEqual((self.meat.stock, self.meat.cost, Bill.objects.get().total), (4000, 15, 47600))
        self.assertEqual(self.get('purchasing/orders')['rows'][0]['invoice']['diff'], 0)

    def test_pnl_and_reconcile(self):
        self.open_cash()
        order = self.send([(self.steak, 1)])
        self.post('kitchen/advance', {'lines': [order['lines'][0]['id']], 'status': 'ready'}, 'COCINA')
        self.pay(order['id'], 10000)
        pnl = self.get('finance/pnl?range=today')
        self.assertEqual((pnl['income'], pnl['food'], pnl['fees']), (8403, 2250, 150))
        self.assertEqual(pnl['categories'][0]['cost'], 2250)
        today = timezone.localdate()
        text = f'{today:%d-%m-%Y};{today:%d-%m-%Y};Transbank;9.850;abc'
        self.assertEqual(self.post('finance/import', {'text': text})['made'], 1)
        self.assertEqual(self.post('finance/import', {'text': text})['skipped'], 1)
        self.assertEqual(self.get('finance/reconcile?range=today')['rows'][0]['status'], 'ok')
        self.assertEqual(Deposit.objects.count(), 1)

    def test_every_screen_endpoint_loads(self):
        self.open_cash()
        self.send([(self.steak, 1)])
        for url in ('home', 'config', 'audit', 'people', 'staff', 'menu', 'menu/engineering', 'stock', 'stock/movements', 'stock/waste', 'stock/counts', 'stock/productions', 'sales', 'cash', 'tips/mine',
                    'purchasing/suggestions', 'purchasing/orders', 'purchasing/prices', 'team/roster', 'team/checklists', 'team/history', 'registers', 'cash?from=2026-12-01&to=2026-12-31', 'team/bonuses', 'crm/customers', 'crm/surveys', 'finance/pnl',
                    'finance/reconcile', 'finance/cashflow', 'tables/qr', 'bookings', 'pulse', 'crud/product', 'crud/bill', 'crud/promotion'):
            with self.subTest(url):
                self.get(url)

    def test_pulse_304(self):
        c = self.clients['ADMIN']
        self.send([(self.beer, 1)])
        tag = c.get('/api/pulse')['ETag']
        self.assertEqual(c.get('/api/pulse', headers={'If-None-Match': tag}).status_code, 304)
        self.send([(self.beer, 1)], 'k2')
        self.assertEqual(c.get('/api/pulse', headers={'If-None-Match': tag}).status_code, 200)


class Paridad(Base):
    """Funciones de RestoApp que la versión nueva debe conservar."""

    def supplier(self):
        return Supplier.objects.create(name='Carnes del Sur', terms_days=30)

    def bill(self, supplier, status=200, **extra):
        line = {'ingredient': self.meat.pk, 'qty': '1000', 'unit': 'base', 'price': '20', 'taxes': ['iva']}
        return self.post('purchasing/bills', {'doc_type': 'factura', 'number': '55', 'supplier': supplier.pk, 'date': '2026-12-01', 'lines': [line, {'description': 'Flete', 'kind': 'other', 'qty': '1', 'price': '1000', 'taxes': ['iva']}], **extra}, status=status)

    def test_monitors_are_separate(self):
        self.send([(self.steak, 1), (self.beer, 2)])
        names = lambda area: [l['name'] for t in self.get(f'kitchen?area={area}', 'COCINA')['tickets'] for l in t['lines']]
        self.assertEqual((names('cocina'), names('barra')), (['Bistec'], ['Cerveza']))
        self.assertEqual(len(self.get('kitchen', 'GARZON')['tickets'][0]['lines']), 2)

    def test_queue_states_and_metrics(self):
        lines = [l['id'] for l in self.send([(self.steak, 1)])['lines']]
        for status in ('cooking', 'ready'):
            self.post('kitchen/advance', {'lines': lines, 'status': status}, 'COCINA')
        self.post('salon/serve', {'lines': lines}, 'GARZON')
        self.assertEqual(self.get('kitchen?area=cocina', 'COCINA')['tickets'], [])
        m = self.get('kitchen/metrics?area=cocina', 'COCINA')
        self.assertEqual((m['done'], m['units'], m['fifo'], m['hour']), (1, 1, 100, 1))
        self.assertEqual(self.get('kitchen/metrics?area=barra', 'COCINA')['done'], 0)

    def test_only_floor_delivers(self):
        order = self.send([(self.steak, 1), (self.beer, 1)])
        steak, beer = [l['id'] for l in order['lines']]
        self.post('kitchen/advance', {'lines': [steak], 'status': 'ready'}, 'COCINA')
        for role in ('COCINA', 'ADMIN'):  # ni siquiera un administrador entrega desde el monitor de cocina
            self.post('kitchen/advance', {'lines': [steak], 'status': 'served'}, role, 400)
        self.post('kitchen/advance', {'lines': [beer], 'status': 'ready'}, 'GARZON', 403)
        self.post('salon/serve', {'lines': [steak]}, 'COCINA', 403)
        self.post(f"orders/{order['id']}/serve", {}, 'COCINA', 403)
        self.post('salon/serve', {'lines': [steak, beer]}, 'GARZON')  # la cerveza aún no está lista
        self.assertEqual([Line.objects.get(pk=i).status for i in (steak, beer)], [Line.SERVED, Line.SENT])

    def test_phone_access(self):
        self.assertEqual(self.clients['GARZON'].get('/comandero/').url, '/#/comandero')
        self.assertIn('/entrar/', self.client.get('/comandero/').url)
        self.assertTrue(self.get('comandero/qr', 'GARZON')['url'].endswith('/comandero/'))
        self.get('comandero/qr', 'COCINA', 403)

    def test_cook_voids_with_reason(self):
        line = self.send([(self.steak, 1)])['lines'][0]['id']
        self.post('kitchen/advance', {'lines': [line], 'status': 'cooking'}, 'COCINA')
        self.post(f'lines/{line}/void', {'reason': 'Insumo agotado'}, 'COCINA')
        line = Line.objects.get(pk=line)
        self.assertEqual((line.status, line.void_reason), (Line.VOID, 'Insumo agotado'))

    def test_open_table_with_name_and_accounts(self):
        order = self.post('orders/open', {'table': self.table.pk, 'guests': 3, 'label': 'Familia Gómez'}, 'GARZON')
        self.assertEqual((order['label'], order['guests']), ('Familia Gómez', 3))
        accounts = [{'n': 1, 'name': 'Camila', 'pax': 1}, {'n': 2, 'name': 'Empresa', 'pax': 2}]
        self.post(f'orders/{order["id"]}/edit', {'accounts': accounts}, 'GARZON')
        order = self.send([(self.steak, 1, {'seat': 1}), (self.beer, 1, {'seat': 2})])
        self.assertEqual([l['seat'] for l in order['lines']], [1, 2])
        order = self.post(f'orders/{order["id"]}/assign', {'lines': [order['lines'][1]['id']], 'seat': 1}, 'GARZON')
        self.assertEqual([l['seat'] for l in order['lines']], [1, 1])
        order = self.post(f'orders/{order["id"]}/edit', {'accounts': accounts[1:]}, 'GARZON')
        self.assertEqual([l['seat'] for l in order['lines']], [0, 0])

    def test_bill_moves_stock_cost_and_expense(self):
        s = self.supplier()
        out = self.bill(s)
        self.meat.refresh_from_db()
        self.assertEqual((self.meat.stock, round(self.meat.cost, 2)), (3000, D('13.33')))
        self.assertEqual((out['net'], out['tax'], out['total'], out['due']), (21000, 3990, 24990, '2026-12-31'))
        self.assertIn('Ya registraste', self.bill(s, status=400)['error'])
        pnl = self.get('finance/pnl?from=2026-12-01&to=2026-12-01')
        self.assertEqual(sum(e['value'] for e in pnl['expenses']), 1000)

    def test_bill_edit_and_void_reverse_stock(self):
        out = self.bill(self.supplier())
        line = {'ingredient': self.meat.pk, 'qty': '500', 'unit': 'base', 'price': '20', 'taxes': ['iva', 'licor']}
        edited = self.post('purchasing/bills', {**out, 'lines': [line], 'total': ''})
        self.meat.refresh_from_db()
        self.assertEqual((self.meat.stock, self.meat.cost, edited['tax']), (2500, D('12.0000'), 5050))
        self.post(f'purchasing/bills/{out["id"]}/void', {'reason': 'Duplicada'})
        self.meat.refresh_from_db()
        self.assertEqual((self.meat.stock, self.meat.cost), (2000, D('10.0000')))
        self.assertEqual(self.get('finance/cashflow')['due'], 0)

    def test_bill_receives_order_once(self):
        s = self.supplier()
        line = {'ingredient': self.meat.pk, 'packs': '1000', 'price': 20}
        first, second = (self.post('purchasing/orders', {'supplier': s.pk, 'lines': [line]})['id'] for _ in range(2))
        for action in ('approved', 'sent'):
            self.post(f'purchasing/orders/{first}/{action}')
        self.bill(s, order=first)
        self.assertEqual(PurchaseOrder.objects.get(pk=first).status, 'received')
        self.post(f'purchasing/orders/{second}/receive', {'lines': []})
        self.meat.refresh_from_db()
        before = self.meat.stock
        self.bill(s, order=second, number='56')
        self.meat.refresh_from_db()
        self.assertEqual(self.meat.stock, before)  # la orden ya había ingresado

    def test_paid_bill_locked_and_bulk_payment(self):
        s = self.supplier()
        a, b = self.bill(s), self.bill(s, number='56')
        self.assertEqual(self.post('bills/pay', {'ids': [a['id'], b['id']], 'date': '2026-12-20', 'method': 'cash'})['count'], 2)
        self.assertEqual(str(Bill.objects.get(pk=a['id']).paid_at), '2026-12-20')
        self.post(f'purchasing/bills/{a["id"]}/void', {'reason': 'x'}, status=400)
        self.post('bills/pay', {'ids': [a['id']]}, 'BODEGA', status=403)

    def test_bill_attachment_is_private(self):
        import tempfile
        from pathlib import Path
        from django.core.files.uploadedfile import SimpleUploadedFile
        pk = self.bill(self.supplier())['id']
        field = Bill._meta.get_field('file')
        with tempfile.TemporaryDirectory() as folder:
            old, field.storage._location = field.storage._location, folder
            for name in ('base_location', 'location'):
                field.storage.__dict__.pop(name, None)
            send = lambda body: self.clients['ADMIN'].post(f'/api/purchasing/bills/{pk}/archivo', {'file': SimpleUploadedFile('a.pdf', body)})
            self.assertEqual(send(b'<html>').status_code, 400)
            self.assertEqual(send(b'%PDF-1.4 x').status_code, 200)
            self.assertTrue(list(Path(folder).rglob('*.pdf')))
            self.assertEqual(self.clients['GARZON'].get(f'/api/purchasing/bills/{pk}/archivo').status_code, 403)
            got = self.clients['ADMIN'].get(f'/api/purchasing/bills/{pk}/archivo')
            self.assertEqual(b''.join(got.streaming_content), b'%PDF-1.4 x')
            got.close()
            field.storage._location = old
            for name in ('base_location', 'location'):
                field.storage.__dict__.pop(name, None)

    def test_untracked_product_never_blocks(self):
        self.steak.track_stock = False
        self.steak.save()
        self.send([(self.steak, 50)])

    def test_individual_permissions(self):
        self.get('purchasing/orders', 'GARZON', 403)
        user = User.objects.get(username='garzon')
        self.post('staff', {'id': next(r['id'] for r in self.get('staff')['rows'] if r['username'] == 'garzon'), 'username': 'garzon', 'first_name': 'G', 'role': 'GARZON', 'grants': {'purchasing': True, 'cash': False}, 'rut': '12.345.678-5', 'employment': 'part'})
        self.assertEqual(Staff.objects.get(user=user).grants, {'purchasing': True})
        self.get('purchasing/orders', 'GARZON')

    def test_profile_password(self):
        self.post('profile', {'current': 'mala', 'password': 'Otra-clave-98'}, 'GARZON', 400)
        self.post('profile', {'current': 'x-local-pass', 'password': 'Otra-clave-98'}, 'GARZON')
        self.assertTrue(User.objects.get(username='garzon').check_password('Otra-clave-98'))
        self.get('profile', 'GARZON')

    def test_compare_expected_against_recorded(self):
        lines = [l['id'] for l in self.send([(self.steak, 1)])['lines']]
        self.post('kitchen/advance', {'lines': lines, 'status': 'ready'}, 'COCINA')
        move(self.meat, Movement.COUNT, -50)
        row = next(r for r in self.get('stock/compare')['rows'] if r['name'] == 'Lomo')
        self.assertEqual((float(row['expected']), float(row['recorded']), float(row['gap'])), (200, 200, 50))

    def test_public_menu_banner_and_order(self):
        self.post('menu/public', {'headline': 'Hola', 'banner_on': True, 'banner_title': 'Hoy', 'banner_product': self.beer.pk, 'featured': [self.beer.pk, self.steak.pk]})
        data = Client().get('/carta/estado').json()
        self.assertEqual((data['headline'], data['banner']['product'], data['stars']), ('Hola', self.beer.pk, [self.beer.pk, self.steak.pk]))

    def test_digital_menu_settings(self):
        self.post('menu/public', {'style': {'accent': '#112233', 'texture': 'pizarra', 'langs': ['en', 'xx'], 'instagram': 'https://www.instagram.com/mi.local/?hl=es', 'web': 'milocal.cl', 'whatsapp': '9 1234 5678', 'inventado': 1}})
        look = Client().get('/carta/estado').json()['style']
        self.assertEqual((look['accent'], look['texture'], look['langs'], look['instagram'], look['web'], look['whatsapp'], 'inventado' in look), ('#112233', 'pizarra', ['en'], 'mi.local', 'https://milocal.cl', '56912345678', False))
        self.post('menu/public', {'headline': 'Solo el título'})
        self.assertEqual(self.get('menu/public')['style']['accent'], '#112233')  # guardar una parte no borra el resto
        for bad in ({'accent': 'red;}'}, {'texture': 'nada'}, {'web': 'javascript:alert(1)'}, {'instagram': 'a b'}, {'pop_start': 'x'}):
            with self.subTest(bad):
                self.post('menu/public', {'style': bad}, status=400)
        self.post('menu/public', {'style': {}}, 'GARZON', 403)
        self.assertEqual(Client().get('/carta/')['X-Frame-Options'], 'SAMEORIGIN')

    def test_digital_menu_schedule_sold_out_and_popup(self):
        now, food = timezone.localtime(), self.steak.category
        self.post('crud/category', {'id': food.pk, 'name': 'Fondos', 'days': [(now.weekday() + 1) % 7], 'section': 'Comida', 'i18n': {'en': {'name': 'Mains'}}})
        names = lambda: [p['name'] for p in Client().get('/carta/estado').json()['products']]
        self.assertEqual(names(), ['Cerveza'])
        self.send([(self.beer, 1)])
        order = lambda: Client().post(f'/m/{self.table.token}/order', json.dumps({'items': [{'product': self.steak.pk, 'qty': 1}]}), content_type='application/json')
        self.assertIn('horario', order().json()['error'])
        self.post('crud/category', {'id': food.pk, 'days': []})
        self.assertEqual(order().status_code, 200)
        Product.objects.filter(pk=self.beer.pk).update(paused=True)
        self.assertEqual(names(), ['Bistec'])
        self.post('menu/public', {'style': {'sold_out': True, 'pop_on': True, 'pop_title': 'Tardeo'}})
        data = Client().get('/carta/estado').json()
        self.assertEqual(({p['name']: p['out'] for p in data['products']}, data['popup']['title']), ({'Bistec': False, 'Cerveza': True}, 'Tardeo'))
        self.assertFalse([k for k in data['style'] if k.startswith('pop_')])
        self.post('menu/public', {'style': {'pop_days': [(now.weekday() + 1) % 7]}})
        self.assertIsNone(Client().get('/carta/estado').json()['popup'])
        self.post('crud/product', {'id': self.steak.pk, 'tags': ['vegano'], 'i18n': {'fr': {'name': 'Bifteck'}}})
        self.post('crud/product', {'id': self.steak.pk, 'tags': ['otro']}, status=400)
        self.post('crud/product', {'id': self.steak.pk, 'i18n': []}, status=400)

    def test_digital_menu_pictures(self):
        from tempfile import TemporaryDirectory

        from django.core.files.uploadedfile import SimpleUploadedFile
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=folder):
            put = lambda kind, body=b'\x89PNG....': self.clients['ADMIN'].post('/api/menu/public', {'kind': kind, 'image': SimpleUploadedFile('a.png', body)})
            for kind in ('portada', 'portada', 'logo', 'logo'):
                self.assertEqual(put(kind).status_code, 200)
            found = self.get('menu/public')['pictures']
            self.assertEqual((len(found['portada']), len(found['logo'])), (2, 1))
            self.post('menu/public', {'covers': [c['id'] for c in reversed(found['portada'])]})
            self.assertEqual(Client().get('/carta/estado').json()['covers'], [c['url'] for c in reversed(found['portada'])])
            self.post('menu/public', {'drop': found['portada'][0]['id']})
            self.assertEqual(len(self.get('menu/public')['pictures']['portada']), 1)
            self.assertEqual((put('otra').status_code, put('logo', b'<svg>').status_code), (400, 400))

    def test_static_files_are_versioned(self):
        from django.conf import settings
        page = self.clients['ADMIN'].get('/').content.decode()
        self.assertRegex(settings.STATIC_URL, r'^/static/[0-9a-f]{10}/$')
        self.assertIn(f'{settings.STATIC_URL}js/app.js', page)
        self.assertNotIn('"/static/js/', page)

    def test_counter_sale_without_table(self):
        self.open_cash()
        order = self.post('orders/send', {'label': 'Mostrador 13:00', 'items': [{'product': self.beer.pk, 'qty': 1}], 'key': 'm1'}, 'GARZON')
        self.assertEqual((order['table'], order['channel'], order['title']), (None, 'barra', 'Mostrador 13:00'))
        self.pay(order['id'], 3001)
        self.assertEqual(Sale.objects.get().total, 3001)

    def test_removed_modules(self):
        for url in ('team/clock', 'team/attendance'):
            self.assertEqual(self.clients['ADMIN'].get(f'/api/{url}').status_code, 404)
        order = self.send([(self.beer, 1)])
        self.open_cash()
        self.pay(order['id'], 3001, method='app', status=400)

    def test_labor_from_shifts_or_payroll(self):
        now = timezone.now()
        Bill.objects.create(kind='payroll', description='Sueldos', date=timezone.localdate(), due=timezone.localdate(), total=90000)
        self.assertEqual(self.get('finance/pnl?range=today')['labor'], 90000)
        Shift.objects.create(user=User.objects.get(username='cocina'), start=now - timedelta(hours=50), end=now - timedelta(hours=48))
        self.assertEqual(self.get('finance/pnl?range=30d')['labor'], 10000)

    def test_kitchen_tips_without_shifts(self):
        self.open_cash()
        self.pay(self.send([(self.steak, 1)])['id'], 11000, tip=1000)
        self.post('cash', {'action': 'close', 'counted': 0}, 'CAJA')
        self.assertEqual({t.pool: t.amount for t in TipPayout.objects.all()}, {'floor': 700, 'back': 300})

    def test_sales_grow_with_each_order(self):
        """Lo comandado suma al día al enviarse; cobrar no cambia el total y anular lo descuenta."""
        self.open_cash()
        day = lambda: (lambda h, m, s: (h['sales'] + h['open'], m['net'] + m['open'], s))(self.get('home')['today'], self.get('sales')['summary'], self.get('salon')['sold_today'])
        self.assertEqual(day(), (0, 0, 0))
        order = self.send([(self.steak, 1)])
        self.assertEqual(day(), (10000,) * 3)
        order = self.send([(self.beer, 1)], key='k2')
        self.assertEqual(day(), (13001,) * 3)
        home = self.get('home')
        self.assertEqual((home['today']['sales'], home['today']['open'], sum(home['hours'])), (0, 13001, 13001))
        self.assertEqual(self.get('sales?range=yesterday')['visits'], [])
        beer = next(l['id'] for l in order['lines'] if l['name'] == 'Cerveza')
        self.post(f'lines/{beer}/void', {'reason': 'Error al pedir'}, 'GARZON')
        self.assertEqual(day(), (10000,) * 3)
        self.pay(order['id'], 11000, tip=1000)
        self.assertEqual(day(), (10000,) * 3)
        self.assertEqual((self.get('home')['today']['open'], self.get('sales')['summary']['open']), (0, 0))
        self.assertNotIn('sold_today', self.get('salon', 'GARZON'))

    def test_rename_account_after_creation(self):
        order = self.send([(self.steak, 1, {'seat': 0})])
        edit = lambda name: self.post(f"orders/{order['id']}/edit", {'accounts': [{'n': 1, 'name': name, 'pax': 1}]}, 'GARZON')
        edit('Persona 1')
        self.post(f"orders/{order['id']}/assign", {'lines': [order['lines'][0]['id']], 'seat': 1}, 'GARZON')
        renamed = edit('Camila')
        self.assertEqual((renamed['accounts'][0]['name'], renamed['lines'][0]['seat']), ('Camila', 1))
        self.assertEqual(self.get('kitchen', 'COCINA')['tickets'][0]['lines'][0]['account'], 'Camila')

    def test_settings_apply_everywhere(self):
        values = {'kitchen_mid': 6, 'kitchen_late': 12, 'pickup_alert': 3, 'booking_notice': 45, 'tip_rate': 12}
        self.assertEqual({k: self.post('config', values)[k] for k in values}, values)
        self.assertEqual(self.get('settings', 'COCINA')['kitchen_late'], 12)  # los monitores lo leen sin ser administradores
        self.assertIn('config', self.get('pulse', 'COCINA'))
        self.post('config', {'tip_rate': 0}, 'GARZON', 403)
        error = self.post('config', {'bar_mid': 9, 'bar_late': 5}, status=400)
        self.assertIn('barra', str(error))
        self.assertEqual(self.get('settings')['bar_mid'], 3)

    def test_floor_closed_without_cash(self):
        order = self.send([(self.beer, 1)])
        booking = self.post('bookings', {'name': 'Ana', 'party': 2, 'at': (timezone.now() + timedelta(minutes=20)).isoformat()})
        self.post('config', {'qr_ordering': True})
        CashSession.objects.all().delete()
        self.assertFalse(self.get('salon', 'GARZON')['cash_open'])
        other = Table.objects.exclude(pk=self.table.pk).first() or Table.objects.create(room=self.table.room, number='99')
        item = [{'product': self.beer.pk, 'qty': 1}]
        for url, data in (
            ('orders/open', {'table': other.pk, 'guests': 2}), ('orders/send', {'table': other.pk, 'items': item, 'key': 'c1'}),
            ('orders/send', {'order': order['id'], 'items': item, 'key': 'c2'}), ('orders/send', {'label': 'Mostrador', 'items': item, 'key': 'c3'}),
            (f"bookings/{booking['id']}/seat", {'table': other.pk}),
        ):
            self.assertIn('caja', str(self.post(url, data, 'ADMIN', 400)))
        qr = self.client.post(f'/m/{self.table.token}/order', json.dumps({'items': item}), content_type='application/json')
        self.assertEqual((qr.status_code, Line.objects.count(), Table.objects.get(pk=other.pk).orders.count()), (400, 1, 0))
        self.assertFalse(self.client.get(f'/m/{self.table.token}/estado').json()['ordering'])
        self.send([(self.beer, 1)])  # reintento de un envío que ya entró: no falla ni duplica
        self.open_cash()
        self.send([(self.beer, 1)], key='c4')
        self.assertEqual(Line.objects.count(), 2)

    def test_registers_are_independent(self):
        """Dos tiendas: cada caja abre, comanda, cobra y cierra sin afectar a la otra."""
        shop = Room.objects.create(name='Heladería')
        stand = Table.objects.create(room=shop, number='H1')
        second = next(r for r in self.post('registers', {'name': 'Tienda 2', 'rooms': [shop.pk]})['rows'] if r['name'] == 'Tienda 2')
        self.assertEqual((second['rooms'], second['main'], second['open']), ([shop.pk], False, False))
        self.post('registers', {'name': 'X'}, 'CAJA', 403)
        self.assertIn('Tienda 2', self.send([(self.beer, 1)], 'h1', stand, status=400)['error'])  # la principal está abierta, esta no
        first = self.send([(self.beer, 1)], 'a1')
        self.assertIn('Elige', self.post('cash', {'action': 'open'}, 'CAJA', 400)['error'])
        self.post('cash', {'action': 'open', 'register': second['id'], 'opening': 1000}, 'CAJA')
        self.assertIn('Elige', self.post('orders/send', {'label': 'M', 'items': [{'product': self.beer.pk, 'qty': 1}], 'key': 'm'}, 'GARZON', 400)['error'])
        other = self.send([(self.beer, 2)], 'h1', stand)
        self.pay(other['id'], 6002, 'ph', method='cash')
        self.assertEqual(Sale.objects.get().session.register.name, 'Tienda 2')
        self.post('registers', {'id': second['id'], 'name': 'Tienda 2', 'active': False}, status=400)
        done = self.post('cash', {'action': 'close', 'register': second['id'], 'counted': 7002}, 'CAJA')  # la mesa 1 es de la otra caja
        self.assertEqual([bool(r['session']) for r in done['registers']], [True, False])
        self.assertEqual(CashSession.objects.exclude(closed_at=None).get().expected, 7002)
        self.assertIn('Mesa 1', self.post('cash', {'action': 'close', 'register': first['register'], 'counted': 0}, 'CAJA', 400)['error'])
        self.post(f"orders/{first['id']}/move", {'table': stand.pk}, 'GARZON', 400)
        self.post('registers', {'id': second['id'], 'name': 'Tienda 2', 'active': False})
        shop.refresh_from_db()
        self.assertEqual(shop.register_id, Register.main().pk)

    def test_room_with_open_orders_keeps_its_register(self):
        self.send([(self.beer, 1)])
        self.assertIn('cuentas abiertas', self.post('registers', {'name': 'Tienda 2', 'rooms': [self.table.room_id]}, status=400)['error'])
        self.assertEqual(Register.objects.count(), 1)

    def test_cash_and_checklist_history(self):
        row = next(c for c in self.get('team/checklists')['rows'] if c['name'] == 'Apertura de cocina')
        self.post('team/checklists', {'id': row['id'], 'answers': [9, -20, True, True, True], 'note': 'Se llamó al técnico'}, 'COCINA')
        Checklist.objects.filter(pk=row['id']).update(items=[{'text': 'Otra cosa', 'type': 'check'}])  # editarla no altera lo firmado
        today = timezone.localdate()
        run = self.get(f'team/history?from={today}&to={today}')['rows'][0]
        self.assertEqual((run['items'][0]['text'], run['answers'][0], run['alerts'], run['by'], run['note']), ('Cámara de refrigeración', 9, 1, 'Cocina', 'Se llamó al técnico'))
        self.assertEqual(self.get('team/history?range=yesterday')['rows'], [])
        self.get('team/history', 'GARZON', 403)
        self.open_cash(5000)
        session = CashSession.objects.get().pk
        self.assertEqual(self.get(f'cash/{session}', 'CAJA', 400).get('expected'), None)  # arqueo ciego
        self.pay(self.send([(self.steak, 1)])['id'], 11000, tip=1000, method='cash')
        self.post('cash', {'action': 'move', 'kind': 'petty', 'amount': 500, 'note': 'Hielo'}, 'CAJA')
        self.post('cash', {'action': 'close', 'counted': 15500}, 'CAJA')
        d = self.get(f'cash/{session}')
        self.assertEqual((d['expected'], d['difference'], d['net'], d['tip_total'], d['count'], d['methods'][0]['value']), (15500, 0, 10000, 1000, 1, 11000))
        self.assertEqual((d['moves'][0]['note'], d['lists'][0]['name'], d['opened_by']), ('Hielo', 'Apertura de cocina', 'Caja'))
        hidden = self.get(f'cash/{session}', 'CAJA')
        self.assertEqual((hidden['expected'], hidden['methods']), (None, []))
        self.assertEqual(self.get('cash?range=yesterday')['history'], [])

    def test_points_only_need_phone(self):
        order = self.send([(self.steak, 1)])
        got = self.post(f"orders/{order['id']}/customer", {'phone': '987654321'}, 'GARZON')['customer']
        self.assertEqual((got['name'], got['nameless']), ('Cliente 4321', True))
        got = self.post(f"orders/{order['id']}/customer", {'phone': '987654321', 'name': 'Eva'}, 'GARZON')['customer']
        self.assertEqual((got['name'], got['nameless'], Customer.objects.count()), ('Eva', False, 1))

    def test_sales_are_grouped_by_table_visit(self):
        order = self.post('orders/open', {'table': self.table.pk, 'guests': 4}, 'GARZON')
        self.post(f"orders/{order['id']}/edit", {'accounts': [{'n': 1, 'name': 'Camila', 'pax': 1}, {'n': 2, 'name': 'Pedro', 'pax': 1}]}, 'GARZON')
        order = self.send([(self.steak, 1, {'seat': 1}), (self.beer, 2, {'seat': 2}), (self.beer, 1)])
        steak = next(l['id'] for l in order['lines'] if l['seat'] == 1)
        first = self.pay(order['id'], 11000, 'v1', mode='items', items=[{'line': steak, 'qty': 1}], tip=1000)
        out = self.get('sales')
        visit, = out['visits']
        self.assertEqual((visit['state'], visit['net'], visit['tip'], visit['total'], visit['due'], len(visit['sales'])), ('open', 19003, 1000, 20003, 9003, 1))
        self.assertEqual([(c['name'], c['net'], c['tip'], c['due']) for c in visit['clients']], [('Camila', 10000, 1000, 0), ('Pedro', 6002, 0, 6002), ('Sin asignar', 3001, 0, 3001)])
        self.assertEqual(out['rows'][0]['who'], 'Camila')
        self.pay(order['id'], 9903, 'v2', tip=900)
        self.pay(self.send([(self.beer, 1)], key='k2', table=self.other)['id'], 3001, 'v3')
        out = self.get('sales')
        visit = next(v for v in out['visits'] if v['id'] == order['id'])
        self.assertEqual((len(out['visits']), len(out['rows']), out['summary']['visits'], float(out['summary']['guests'])), (2, 3, 2, 6.0))  # 4 + 2: pagar por partes no suma gente
        self.assertEqual((visit['state'], visit['total'], sum(c['total'] for c in visit['clients']), visit['due']), ('paid', 20903, 20903, 0))
        self.assertEqual(sum(v['net'] for v in out['visits']), out['summary']['net'])
        self.post(f"sales/{first['sale']}/void", {'reason': 'Error'})
        visit = next(v for v in self.get('sales')['visits'] if v['id'] == order['id'])
        self.assertEqual((visit['state'], visit['voids'], visit['total']), ('paid', 1, 9903))
        self.assertEqual(self.clients['ADMIN'].get(f"/api/sales/{first['sale']}/ticket.pdf?mesa=1").status_code, 200)

    def test_cash_totals_only_for_supervisors(self):
        self.pay(self.send([(self.steak, 1)])['id'], 11000, tip=1000, method='cash')
        sold = {'net': 10000, 'tip': 1000, 'total': 11000}
        self.assertEqual((self.get('cash')['registers'][0]['session']['sold'], self.get('cash', 'CAJA')['registers'][0]['session']['sold']), (sold, None))
        self.post('cash', {'action': 'close', 'counted': 0}, 'CAJA')
        row, hidden = self.get('cash')['history'][0], self.get('cash', 'CAJA')['history'][0]
        self.assertEqual((row['sold'], hidden['sold']), (sold, None))
        self.assertEqual((self.get(f"cash/{row['id']}")['visits'][0]['total'], self.get(f"cash/{row['id']}", 'CAJA')['visits']), (11000, []))

    def test_no_tax_documents_on_sales(self):
        self.pay(self.send([(self.beer, 1)])['id'], 3001)
        out = self.get('sales')
        self.assertFalse({'doc', 'doc_status', 'folio', 'receiver'} & set(out['rows'][0]))
        self.assertNotIn('pending_docs', out['summary'])
        self.post(f"sales/{out['rows'][0]['id']}/folio", {'folio': '1'}, status=400)

    def test_bill_of_a_single_account(self):
        order = self.post('orders/open', {'table': self.table.pk, 'guests': 3}, 'GARZON')
        self.post(f"orders/{order['id']}/edit", {'accounts': [{'n': 1, 'name': 'Camila', 'pax': 1}, {'n': 2, 'name': 'Empresa', 'pax': 2}]}, 'GARZON')
        order = self.send([(self.steak, 1, {'seat': 1}), (self.beer, 2, {'seat': 2}), (self.beer, 1)])
        public, base = Client(), f"/c/{order['token']}"
        bill = lambda q='': public.get(f'{base}/estado{q}').json()
        one, two, rest, whole = bill('?cuenta=1'), bill('?cuenta=2'), bill('?cuenta=0'), bill()
        self.assertEqual(([l['name'] for l in one['lines']], one['due'], one['total'], one['title'], one['accounts']), (['Bistec'], 10000, 11000, 'Mesa 1 · Camila', []))
        self.assertEqual((two['due'], two['guests'], rest['due']), (6002, 2, 3001))
        self.assertEqual(one['due'] + two['due'] + rest['due'], whole['due'])
        self.assertEqual([public.get(f'{base}/{u}').status_code for u in ('?cuenta=9', 'estado?cuenta=x', '?cuenta=2', 'cuenta.pdf?cuenta=2')], [404, 404, 200, 200])
        self.assertTrue(self.get(f"orders/{order['id']}/qr?cuenta=2", 'GARZON')['url'].endswith('?cuenta=2'))
        self.get(f"orders/{order['id']}/qr?cuenta=9", 'GARZON', 400)
        join = lambda n, phone: public.post(f'{base}/register?cuenta={n}', json.dumps({'phone': phone, 'name': 'Ana'}), content_type='application/json')
        steak = next(l['id'] for l in order['lines'] if l['seat'] == 1)
        sale = self.pay(order['id'], 11000, mode='items', items=[{'line': steak, 'qty': 1}], tip=1000)
        one, two = bill('?cuenta=1'), bill('?cuenta=2')
        self.assertEqual((sale['closed'], one['closed'], one['paid_total'], one['paid_tip'], one['joinable']), (False, True, 11000, 1000, True))
        self.assertEqual((two['closed'], two['due'], two['paid_total']), (False, 6002, 0))
        self.assertEqual(join(1, '987654321').json()['earned'], 300)
        join(1, '911112222')  # la segunda vez no reasigna ni duplica
        self.assertEqual((Customer.objects.get(phone='56987654321').points, Order.objects.get().customer_id), (300, None))
        self.assertEqual(self.clients['ADMIN'].get(f"/api/sales/{sale['sale']}/ticket.pdf").status_code, 200)

    def test_voided_products_stay_visible_but_are_not_charged(self):
        order = self.send([(self.steak, 3), (self.beer, 1)])
        steak, beer = (l['id'] for l in order['lines'])
        order = self.post(f'lines/{steak}/void', {'qty': 1, 'reason': 'Error al pedir'}, 'GARZON')
        self.assertEqual(([(l['name'], l['qty']) for l in order['lines']], order['due']), ([('Bistec', 2), ('Cerveza', 1)], 23001))
        gone = order['voided'][0]
        self.assertEqual((gone['name'], gone['qty'], gone['amount'], gone['reason'], bool(gone['by'] and gone['at'])), ('Bistec', 1, 10000, 'Error al pedir', True))
        order = self.post(f'lines/{beer}/void', {'reason': 'Demora'}, 'GARZON')
        self.assertEqual((len(order['lines']), len(order['voided']), order['due']), (1, 2, 20000))
        tickets = self.get('kitchen', 'COCINA')['tickets']
        self.assertEqual([(l['name'], l['qty']) for t in tickets for l in t['lines']], [('Bistec', 2)])
        bill = Client().get(f"/c/{order['token']}/estado").json()
        self.assertEqual(([(l['name'], l['qty']) for l in bill['lines']], bill['due']), ([('Bistec', 2)], 20000))
        self.assertTrue(self.pay(order['id'], 20000)['closed'])

    def test_kitchen_is_told_about_voided_products(self):
        order = self.send([(self.steak, 2), (self.beer, 1)])
        line = {l['name']: l['id'] for l in order['lines']}
        board = lambda area, role='COCINA': self.get(f'kitchen?area={area}', role)['tickets']
        self.post(f"lines/{line['Bistec']}/void", {'qty': 1, 'reason': 'Error al pedir'}, 'GARZON')
        ticket = board(Line.objects.get(pk=line['Bistec']).station.area)[0]
        self.assertEqual(([l['qty'] for l in ticket['lines']], [(v['qty'], v['reason'], v['seen']) for v in ticket['voided']]), ([1], [(1, 'Error al pedir', False)]))
        self.post(f"lines/{line['Bistec']}/void", {'reason': 'Demora'}, 'GARZON')
        area = Line.objects.get(pk=line['Bistec']).station.area
        ticket = next(t for t in board(area) if t['voided'])
        self.assertEqual(sum(v['qty'] for v in ticket['voided']), 2)
        self.assertFalse(any(t['voided'] for t in self.get('kitchen', 'GARZON')['tickets']))  # el salón no la recibe como comanda
        self.post('kitchen/seen', {'lines': [v['id'] for v in ticket['voided']]}, 'GARZON', 403)
        self.post('kitchen/seen', {'lines': [v['id'] for v in ticket['voided']]}, 'COCINA')
        self.assertFalse(any(not v['seen'] for t in board(area) for v in t['voided']))
        self.post('kitchen/seen', {'lines': [line['Cerveza']]}, 'COCINA')  # solo afecta a lo anulado
        self.assertFalse(Line.objects.get(pk=line['Cerveza']).void_seen)

    def test_kitchen_own_void_needs_no_notice(self):
        line = self.send([(self.steak, 1)])['lines'][0]['id']
        self.post(f'lines/{line}/void', {'reason': 'Insumo agotado', 'seen': True}, 'COCINA')
        self.assertTrue(Line.objects.get(pk=line).void_seen)
        self.assertEqual(self.get('kitchen?area=cocina', 'COCINA')['tickets'], [])

    def split_table(self):
        order = self.post('orders/open', {'table': self.table.pk, 'guests': 2}, 'GARZON')
        self.post(f"orders/{order['id']}/edit", {'accounts': [{'n': 1, 'name': 'Camila', 'pax': 1}, {'n': 2, 'name': 'Empresa', 'pax': 1}]}, 'GARZON')
        order = self.send([(self.steak, 1, {'seat': 1}), (self.steak, 2, {'seat': 2})])
        public = Client()
        go = lambda n, action, **data: public.post(f"/c/{order['token']}/{action}{'' if n is None else f'?cuenta={n}'}", json.dumps(data), content_type='application/json')
        return order, go, {l['seat']: l['id'] for l in order['lines']}

    def test_each_account_has_its_own_points(self):
        ana = Customer.objects.create(name='Ana Ruiz', phone='56911111111', points=4000)
        order, go, line = self.split_table()
        one = go(1, 'join', phone='911111111').json()
        self.assertEqual((one['member']['name'], one['member']['points'], one['member']['use'], one['will_earn'], one['total']), ('Ana', 4000, 0, 300, 11000))
        self.assertEqual(go(1, 'join', phone='922222222').status_code, 400)
        one = go(1, 'redeem', on=True).json()
        self.assertEqual((one['member']['use'], one['total'], one['will_earn']), (4000, 7000, 180))
        self.assertEqual(go(2, 'redeem', on=True).status_code, 400)
        two = go(2, 'register', phone='922222222', name='Beto').json()
        self.assertEqual((two['member']['points'], two['will_earn']), (0, 600))
        state = self.get('salon')['orders'][0]
        self.assertEqual(([(m['seat'], m['redeem']) for m in state['members']], state['customer']), ([(1, True), (2, False)], None))
        # el canje solo vale para la cuenta de Ana
        self.pay(order['id'], 16000, key='x', status=400, mode='items', items=[{'line': line[2], 'qty': 2}], points=4000)
        paid = self.pay(order['id'], 6000, key='a', mode='items', items=[{'line': line[1], 'qty': 1}], points=4000)
        ana.refresh_from_db()
        self.assertEqual((paid['earned'], ana.points), (180, 180))
        self.assertFalse(self.get('salon')['orders'][0]['members'][0]['redeem'])
        self.post(f"sales/{paid['sale']}/void", {'reason': 'Error'})
        ana.refresh_from_db()
        self.assertEqual(ana.points, 4000)
        # si alguien paga toda la mesa, cada cuenta igual gana lo suyo
        paid = self.pay(order['id'], 30000, key='b')
        ana.refresh_from_db()
        self.assertEqual((paid['earned'], paid['closed'], ana.points, Customer.objects.get(name='Beto').points), (900, True, 4300, 600))
        self.post(f"sales/{paid['sale']}/void", {'reason': 'Error'})
        ana.refresh_from_db()
        self.assertEqual((ana.points, Customer.objects.get(name='Beto').points), (4000, 0))

    def test_table_customer_and_late_account(self):
        Customer.objects.create(name='Ana', phone='56911111111')
        order, go, line = self.split_table()
        go(None, 'join', phone='911111111')
        self.pay(order['id'], 10000, key='a', mode='items', items=[{'line': line[1], 'qty': 1}])
        self.assertEqual(Customer.objects.get().points, 300)  # sin cliente propio, los gana el de la mesa
        one = go(1, 'join', phone='911111111')
        self.assertEqual(one.status_code, 400)
        self.assertTrue(Client().get(f"/c/{order['token']}/estado?cuenta=1").json()['covered'])
        go(2, 'register', phone='922222222', name='Beto')
        self.pay(order['id'], 20000, key='b')
        self.assertEqual(sorted(Customer.objects.values_list('name', 'points')), [('Ana', 300), ('Beto', 600)])

    def test_late_join_after_paying_everything_together(self):
        order, go, line = self.split_table()
        self.pay(order['id'], 30000)
        self.assertEqual(go(2, 'register', phone='922222222', name='Beto').json()['earned'], 600)
        self.assertEqual(go(None, 'register', phone='933333333', name='Caro').json()['earned'], 300)  # el resto
        self.assertEqual(go(1, 'register', phone='944444444', name='Dani').status_code, 400)

    def test_leave_account_and_assign_from_floor(self):
        order, go, line = self.split_table()
        go(1, 'register', phone='922222222', name='Beto')
        self.assertIsNone(go(1, 'leave').json()['member'])
        out = self.post(f"orders/{order['id']}/customer", {'phone': '955555555', 'seat': 1}, 'GARZON')
        self.assertEqual((out['members'][0]['seat'], out['members'][0]['nameless'], out['customer']), (1, True, None))
        self.post(f"orders/{order['id']}/customer", {'phone': '955555555', 'seat': 9}, 'GARZON', 400)
        self.assertEqual(go(1, 'register', name='Eva').json()['member'], {'name': 'Eva', 'nameless': False, 'points': 0, 'redeem': False, 'use': 0, 'leave': True})

    def test_each_account_can_leave_an_opinion(self):
        order, go, line = self.split_table()
        go(1, 'register', phone='922222222', name='Beto')
        self.assertTrue(go(1, 'survey', rating=2, comment='Lento').json()['survey'])
        self.assertEqual(go(1, 'survey', rating=5).status_code, 400)
        self.assertEqual(go(2, 'survey', rating=5).status_code, 200)
        self.assertFalse(Client().get(f"/c/{order['token']}/estado").json()['survey'])
        rows = {r['rating']: r for r in self.get('crm/surveys')['rows']}
        self.assertEqual((rows[2]['title'], rows[2]['customer'], rows[2]['comment'], rows[5]['customer']), ('Mesa 1 · Camila', 'Beto', 'Lento', ''))

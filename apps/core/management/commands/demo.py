import random
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal as D

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.core.base_data import ensure_base
from apps.core.models import Config, Staff
from apps.crm.models import Customer, PointEntry, Survey
from apps.finance.models import Deposit
from apps.menu.models import Category, Modifier, ModifierGroup, Product, Promotion, Station
from apps.purchasing.models import Bill, PricePoint, PurchaseLine, PurchaseOrder, Supplier
from apps.salon.models import Booking, Line, Order, Room, Table
from apps.sales.models import CashSession, Payment, Sale, SaleLine
from apps.stock.models import Ingredient, Movement, RecipeLine, Warehouse
from apps.stock.services import Kitchen, move, refresh_availability
from apps.team.models import Shift

# nombre: unidad, costo por formato, formato, cantidad por formato, stock en formatos, mínimo, bodega, proveedor
ITEMS = {
    'Lomo vetado': ('g', 11900, 'kg', 1000, 16, 4, 0, 0), 'Salmón': ('g', 13500, 'kg', 1000, 9, 3, 0, 1), 'Reineta': ('g', 7900, 'kg', 1000, 8, 3, 0, 1),
    'Pechuga de pollo': ('g', 4900, 'kg', 1000, 12, 4, 0, 0), 'Papa': ('g', 950, 'saco 25 kg', 25000, 2, 1, 0, 2), 'Arroz': ('g', 1400, 'kg', 1000, 15, 3, 0, 3),
    'Tomate': ('g', 1500, 'kg', 1000, 14, 4, 0, 2), 'Lechuga': ('un', 900, 'unidad', 1, 20, 6, 0, 2), 'Cebolla': ('g', 950, 'kg', 1000, 15, 3, 0, 2),
    'Palta': ('g', 4800, 'kg', 1000, 7, 3, 0, 2), 'Limón': ('g', 1900, 'kg', 1000, 10, 3, 0, 2), 'Crema': ('ml', 3200, 'litro', 1000, 8, 2, 0, 3),
    'Queso parmesano': ('g', 13900, 'kg', 1000, 3, 1, 0, 3), 'Huevo': ('un', 6900, 'bandeja 30', 30, 6, 2, 0, 3), 'Harina': ('g', 1100, 'kg', 1000, 14, 3, 0, 3),
    'Azúcar': ('g', 1200, 'kg', 1000, 10, 2, 0, 3), 'Leche condensada': ('ml', 2300, 'tarro', 400, 14, 4, 0, 3), 'Aceite de oliva': ('ml', 8900, 'litro', 1000, 5, 1, 0, 3),
    'Pisco': ('ml', 7900, 'botella', 750, 14, 4, 1, 4), 'Ron': ('ml', 8900, 'botella', 750, 8, 2, 1, 4), 'Gin': ('ml', 12900, 'botella', 750, 7, 2, 1, 4),
    'Vino tinto': ('ml', 4900, 'botella', 750, 24, 6, 1, 4), 'Cerveza artesanal': ('un', 1450, 'botella', 1, 90, 24, 1, 4), 'Bebida lata': ('un', 620, 'lata', 1, 140, 48, 1, 4),
    'Agua mineral': ('un', 480, 'botella', 1, 90, 24, 1, 4), 'Agua tónica': ('ml', 1100, 'botella', 1000, 14, 4, 1, 4), 'Menta': ('g', 900, 'atado', 60, 9, 3, 1, 2), 'Café en grano': ('g', 14900, 'kg', 1000, 3, 1, 1, 3),
}
PREPS = {  # rendimiento, unidad, stock, mínimo, duración, receta
    'Salsa de tomate': (1000, 'g', 2600, 1000, 4, {'Tomate': 1300, 'Cebolla': 150, 'Aceite de oliva': 40}),
    'Puré de papas': (1000, 'g', 3200, 1200, 2, {'Papa': 1100, 'Crema': 120}),
    'Leche de tigre': (1000, 'ml', 1500, 500, 2, {'Limón': 1500, 'Reineta': 120, 'Cebolla': 80}),
    'Jarabe de goma': (1000, 'ml', 2400, 500, 20, {'Azúcar': 800}),
    'Pebre': (1000, 'g', 1800, 600, 2, {'Tomate': 700, 'Cebolla': 250, 'Aceite de oliva': 50}),
}
MENU = [  # categoría, ícono, estación, tiempo, [(nombre, precio, minutos, descripción, alérgenos, receta, bono)]
    ('Entradas', 'salad', 1, 1, [
        ('Ceviche de reineta', 10900, 8, 'Leche de tigre, cebolla morada y palta.', 'Pescado', {'Reineta': 160, 'Leche de tigre': 90, 'Cebolla': 40, 'Palta': 50}, 0),
        ('Ensalada César', 8900, 6, 'Lechuga, pollo grillado y parmesano.', 'Lácteos, huevo, gluten', {'Lechuga': .5, 'Pechuga de pollo': 120, 'Queso parmesano': 25, 'Huevo': 1}, 0),
        ('Empanadas de queso (4)', 6900, 9, 'Masa casera y pebre.', 'Gluten, lácteos', {'Harina': 160, 'Queso parmesano': 45, 'Pebre': 60}, 0)]),
    ('Fondos', 'plate', 0, 2, [
        ('Lomo a lo pobre', 17900, 18, 'Lomo vetado, papas fritas, cebolla y huevos.', 'Huevo', {'Lomo vetado': 280, 'Papa': 300, 'Cebolla': 120, 'Huevo': 2}, 0),
        ('Salmón con puré', 16900, 15, 'Salmón a la plancha y puré rústico.', 'Pescado, lácteos', {'Salmón': 220, 'Puré de papas': 220, 'Limón': 30}, 0),
        ('Chorrillana para dos', 18900, 16, 'Papas, lomo, cebolla caramelizada y huevo.', 'Huevo', {'Papa': 500, 'Lomo vetado': 260, 'Cebolla': 220, 'Huevo': 3}, 0),
        ('Pollo al pomodoro', 12900, 14, 'Pechuga, salsa de tomate y arroz.', 'Lácteos', {'Pechuga de pollo': 220, 'Salsa de tomate': 150, 'Arroz': 90, 'Queso parmesano': 20}, 0)]),
    ('Postres', 'cake', 3, 3, [
        ('Leche asada', 4900, 4, 'Receta de la casa.', 'Lácteos, huevo', {'Leche condensada': 90, 'Huevo': 1, 'Azúcar': 30}, 300),
        ('Pie de limón', 5500, 4, 'Merengue suave.', 'Gluten, lácteos, huevo', {'Harina': 45, 'Leche condensada': 80, 'Limón': 60, 'Huevo': 1}, 300)]),
    ('Cócteles', 'cocktail', 2, 0, [
        ('Pisco sour', 6500, 5, 'Pisco, limón de pica y goma.', 'Huevo', {'Pisco': 90, 'Limón': 60, 'Jarabe de goma': 30, 'Huevo': .3}, 200),
        ('Mojito', 6900, 5, 'Ron, menta y limón.', '', {'Ron': 60, 'Menta': 8, 'Limón': 40, 'Jarabe de goma': 25}, 200),
        ('Gin tonic', 7500, 4, 'Gin, tónica y limón.', '', {'Gin': 60, 'Agua tónica': 200, 'Limón': 15}, 200),
        ('Copa de vino tinto', 5200, 2, 'Carménère del valle.', 'Sulfitos', {'Vino tinto': 180}, 200)]),
    ('Bebidas', 'glass', 2, 0, [
        ('Bebida en lata', 2500, 1, 'Normal o zero.', '', {'Bebida lata': 1}, 0), ('Agua mineral', 2200, 1, 'Con o sin gas.', '', {'Agua mineral': 1}, 0),
        ('Cerveza artesanal', 4500, 1, '500 cc.', 'Gluten', {'Cerveza artesanal': 1}, 100), ('Café espresso', 2400, 3, 'Grano de tostado medio.', '', {'Café en grano': 9}, 0)]),
]
PEOPLE = [('admin', 'Andrea', 'Rojas', 'ADMIN', 7500), ('sofia', 'Sofía', 'Vera', 'SUPERVISOR', 5600), ('diego', 'Diego', 'Mora', 'GARZON', 3600), ('camila', 'Camila', 'Soto', 'GARZON', 3600),
          ('tomas', 'Tomás', 'Leiva', 'COCINA', 4700), ('ines', 'Inés', 'Paz', 'COCINA', 4500), ('bruno', 'Bruno', 'Ríos', 'BARRA', 4100), ('clara', 'Clara', 'Fuentes', 'CAJA', 3900), ('raul', 'Raúl', 'Pino', 'BODEGA', 3900)]


class Command(BaseCommand):
    help = 'Crea un restaurante ficticio con 28 días de operación, para probar. Solo sobre una base vacía.'

    def add_arguments(self, parser):
        parser.add_argument('--clave', required=True, help='Contraseña común para los usuarios de prueba')

    def handle(self, clave, **options):
        call_command('migrate', verbosity=0)
        with transaction.atomic():
            self.build(clave)

    def build(self, clave):
        if Product.objects.exists() or Order.objects.exists():
            raise CommandError('La base ya tiene datos. Usa DB_FILE=demo.sqlite3 para crear una aparte.')
        rng = random.Random(7)
        ensure_base()
        config = Config.get()
        config.restaurant_name, config.address = 'Casa Demo', 'Dirección de ejemplo 123'
        config.save()
        users = {}
        for username, first, last, role, cost in PEOPLE:
            user = User.objects.create_user(username, password=clave, first_name=first, last_name=last, is_staff=role == 'ADMIN', is_superuser=role == 'ADMIN')
            staff = Staff(user=user, role=role, hourly_cost=cost)
            staff.set_pin('1234')
            staff.save()
            users[username] = user

        room = Room.objects.create(name='Salón principal', position=0)
        bar_room = Room.objects.create(name='Barra', position=1, channel='barra')
        terrace = Room.objects.create(name='Terraza', position=2)
        spots = [(room, n, 40 + (n - 1) % 4 * 200, 40 + (n - 1) // 4 * 180, 'circle' if n in (2, 7) else 'square', 130 if n in (2, 7) else 150, 130 if n in (2, 7) else 110, 2 if n in (2, 7) else 6 if n in (5, 10) else 4) for n in range(1, 13)]
        spots += [(bar_room, 20 + n, 40 + n * 130, 80, 'circle', 90, 90, 1) for n in range(1, 7)] + [(terrace, 30 + n, 40 + (n - 1) % 4 * 200, 40 + (n - 1) // 4 * 180, 'square', 130, 110, 4) for n in range(1, 7)]
        tables = [Table.objects.create(room=r, number=str(n), x=x, y=y, shape=s, w=w, h=h, seats=c) for r, n, x, y, s, w, h, c in spots]

        suppliers = [Supplier.objects.create(name=n, lead_days=l, terms_days=t, phone=p) for n, l, t, p in [
            ('Carnes del Sur', 2, 30, '56900000001'), ('Pesquera Austral', 1, 15, '56900000002'), ('Verduras La Vega', 1, 7, '56900000003'), ('Abarrotes Central', 3, 30, '56900000004'), ('Distribuidora Andes', 3, 30, '56900000005')]]
        stores, today, now = list(Warehouse.objects.all()), timezone.localdate(), timezone.now()
        items = {}
        for name, (unit, price, pack, qty, stock, low, store, supplier) in ITEMS.items():
            i = Ingredient.objects.create(name=name, unit=unit, cost=D(price if qty != 25000 else price * 25) / qty, pack_name=pack, pack_qty=qty, min_stock=low * qty, warehouse=stores[store], supplier=suppliers[supplier])
            move(i, Movement.INITIAL, stock * qty, expires=today + timedelta(days=rng.randint(1, 6)) if supplier in (0, 1, 2) else today + timedelta(days=120), note='Stock inicial')
            for back, factor in ((75, .94), (40, 1), (6, 1.14 if name in ('Palta', 'Salmón') else 1.01)):
                PricePoint.objects.create(ingredient=i, supplier=suppliers[supplier], unit_price=i.cost * D(factor), at=today - timedelta(days=back))
            if name in ('Tomate', 'Palta', 'Papa', 'Limón'):
                PricePoint.objects.create(ingredient=i, supplier=suppliers[3], unit_price=i.cost * D('0.93'), at=today - timedelta(days=9))
            items[name] = i
        for name, (yields, unit, stock, low, days, recipe) in PREPS.items():
            i = Ingredient.objects.create(name=name, unit=unit, is_prep=True, yield_qty=yields, min_stock=low, shelf_days=days, warehouse=stores[1 if name.startswith('Jarabe') else 0], pack_name='lote', pack_qty=yields)
            RecipeLine.objects.bulk_create([RecipeLine(prep=i, ingredient=items[k], quantity=v) for k, v in recipe.items()])
            move(i, Movement.INITIAL, stock, expires=today + timedelta(days=days), note='Stock inicial')
            items[name] = i

        doneness = ModifierGroup.objects.create(name='Término de cocción', min_choices=1, max_choices=1)
        quick = ModifierGroup.objects.create(name='Ajustes rápidos', max_choices=5)
        extras = ModifierGroup.objects.create(name='Agregados', max_choices=3)
        for n in ('Inglesa', 'A punto', 'Tres cuartos', 'Bien cocido'):
            Modifier.objects.create(group=doneness, name=n)
        for n in ('Sin sal', 'Sin gluten', 'Sin lácteos', 'Sin cebolla', 'Salsa aparte'):
            Modifier.objects.create(group=quick, name=n)
        for n, p, i, q in (('Palta', 1800, 'Palta', 60), ('Huevo frito', 900, 'Huevo', 1), ('Papas fritas', 2500, 'Papa', 200)):
            Modifier.objects.create(group=extras, name=n, price=p, ingredient=items[i], quantity=q)
        stations, products = list(Station.objects.all()), []
        for position, (cat, icon, station, course, dishes) in enumerate(MENU):
            category = Category.objects.create(name=cat, icon=icon, position=position, color=('#0891B2', '#EA580C', '#DB2777', '#7C3AED', '#059669')[position % 5])
            for n, price, minutes, text, allergens, recipe, bonus in dishes:
                p = Product.objects.create(name=n, price=price, cook_minutes=minutes, description=text, allergens=allergens, bonus=bonus, category=category, station=stations[station], course=course, featured=n in ('Pisco sour', 'Lomo a lo pobre', 'Ceviche de reineta'))
                RecipeLine.objects.bulk_create([RecipeLine(product=p, ingredient=items[k], quantity=D(str(v))) for k, v in recipe.items()])
                if course == 2:
                    p.groups.add(quick, extras)
                elif course == 1:
                    p.groups.add(quick)
                if 'Lomo a' in n:
                    p.groups.add(doneness)
                products.append(p)
        happy = Promotion.objects.create(name='Happy Hour 2x1', kind='2x1', days=[0, 1, 2, 3, 4], start=time(17), end=time(20))
        happy.categories.add(Category.objects.get(name='Cócteles'))

        names = ['Valentina Muñoz', 'Matías Contreras', 'Fernanda Silva', 'Joaquín Reyes', 'Antonia Vidal', 'Benjamín Castro', 'Isidora Lagos', 'Vicente Bravo', 'Catalina Núñez', 'Martín Olivares']
        customers = [Customer.objects.create(name=n, phone=f'5690000100{i}', marketing=i % 3 != 0, birthday=today.replace(year=1990, day=min(20, 5 + i)) if i < 3 else None, allergies='Mariscos' if i == 1 else '') for i, n in enumerate(names)]
        self.history(rng, users, tables, products, customers, today, config)

        for kind, text, days, total, monthly in (('rent', 'Arriendo local', 5, 2400000, True), ('utilities', 'Electricidad', 3, 412000, False), ('utilities', 'Agua', 9, 138000, False), ('marketing', 'Publicidad redes', 12, 180000, False)):
            Bill.objects.create(kind=kind, description=text, date=today - timedelta(days=min(3, today.day - 1)), due=today + timedelta(days=days), total=total, monthly=monthly)
        for i, s in enumerate(suppliers[:3]):
            Bill.objects.create(kind='food', supplier=s, number=str(4500 + i), date=today - timedelta(days=5), due=today + timedelta(days=4 + i * 5), total=280000 + 95000 * i)
        for back, s in ((6, 0), (6, 2), (9, 4)):
            po = PurchaseOrder.objects.create(supplier=suppliers[s], status='received', expected=today - timedelta(days=back), received_at=now - timedelta(days=back - (s == 4)))
            for i in [x for x in items.values() if x.supplier_id == suppliers[s].pk][:3]:
                PurchaseLine.objects.create(order=po, ingredient=i, packs=5, received=5 if s else 4, pack_name=i.pack_name, pack_qty=i.pack_qty, price=round(i.cost * i.pack_qty))
        for n, who, party, hours, source in (('Valentina Muñoz', 0, 4, 2, 'instagram'), ('Grupo Reyes', 3, 6, 3, 'whatsapp'), ('Antonia Vidal', 4, 2, 4, 'whatsapp')):
            Booking.objects.create(name=n, source=source, phone=customers[who].phone, customer=customers[who], party=party, at=now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=hours), table=next(t for t in tables if t.seats >= party and not t.bookings.exists()))
        refresh_availability()
        self.stdout.write(self.style.SUCCESS('Demo lista. Usuarios: ' + ', '.join(p[0] for p in PEOPLE) + ' · PIN 1234'))

    def history(self, rng, users, tables, products, customers, today, config):
        kitchen, moves, sale_lines, payments, shifts, deposits = Kitchen(), [], [], [], [], defaultdict(int)
        weights = {'Entradas': 2, 'Fondos': 4, 'Postres': 1.3, 'Cócteles': 3, 'Bebidas': 4}
        at = lambda day, h, m=0: timezone.make_aware(datetime.combine(day, time(h % 24, m))) + timedelta(days=h // 24)
        for back in range(28, 0, -1):
            day = today - timedelta(days=back)
            session = CashSession.objects.create(opening=50000, opened_by=users['clara'], closed_by=users['clara'])
            use, cash = defaultdict(D), 0
            for _ in range(rng.randint(15, 20) + (12 if day.weekday() in (4, 5) else 0)):
                channel = rng.choices(['salon', 'barra'], [80, 20])[0]
                moment = at(day, rng.choices([12, 13, 14, 15, 18, 19, 20, 21, 22], [3, 6, 5, 2, 2, 4, 6, 6, 3])[0], rng.randint(0, 59))
                guests, waiter = (1 if channel != 'salon' else rng.choice([2, 2, 2, 3, 4, 4, 5])), users[rng.choice(['diego', 'camila'])]
                customer = rng.choice(customers[:7]) if rng.random() < .3 else None
                order = Order.objects.create(table=rng.choice(tables[:12]) if channel == 'salon' else None, channel=channel, label='' if channel == 'salon' else 'Mostrador', status='closed', guests=guests, waiter=waiter, customer=customer, closed_at=moment + timedelta(minutes=rng.randint(45, 95)))
                Order.objects.filter(pk=order.pk).update(opened_at=moment)
                picked = defaultdict(int)
                for p in rng.choices(products, [weights[p.category.name] / 3 for p in products], k=max(2, round(guests * 2.3))):
                    picked[p] += 1
                subtotal = sum(p.price * q for p, q in picked.items())
                tip = round(subtotal * rng.choice([0, .1, .1, .1, .12]))
                sale = Sale.objects.create(order=order, session=session, key=f'demo-{order.pk}', channel=channel, label=order.title, subtotal=subtotal, tip=tip, total=subtotal + tip, guests=guests, waiter=waiter, customer=customer, user=waiter, points_earned=round(subtotal * .03) if customer else 0)
                Sale.objects.filter(pk=sale.pk).update(at=order.closed_at)
                for p, q in picked.items():
                    sale_lines.append(SaleLine(sale=sale, product=p, category=p.category.name, name=p.name, qty=q, amount=p.price * q, net_amount=p.price * q, cost=round(kitchen.product_cost(p.pk) * q, 2), bonus=p.bonus * q, by=waiter))
                    for row in kitchen.products[p.pk]:
                        use[row.ingredient_id] += row.quantity * q
                method = rng.choices(['cash', 'debit', 'credit', 'transfer'], [14, 46, 32, 8])[0]
                fee = round(sale.total * config.fees[method] / 100)
                payments.append(Payment(sale=sale, method=method, amount=sale.total, fee=fee))
                if method == 'cash':
                    cash += sale.total
                else:
                    deposits[(day, {'debit': 'card', 'credit': 'card'}.get(method, method))] += sale.total - fee
                if customer:
                    customer.points += sale.points_earned
                    PointEntry.objects.create(customer=customer, points=sale.points_earned, note=f'Venta {sale.pk}')
                if rng.random() < .12:
                    Survey.objects.create(order=order, rating=rng.choices([2, 3, 4, 5], [1, 2, 5, 9])[0], comment=rng.choice(['', 'Muy rico todo', 'Demoró un poco el fondo', 'Excelente atención']), resolved=back > 5)
            closed = at(day, 24)
            CashSession.objects.filter(pk=session.pk).update(day=day, opened_at=at(day, 11), closed_at=closed, expected=50000 + cash, counted=max(0, 50000 + cash + rng.choice([0, 0, 0, -1000, 500])))
            for pk, quantity in use.items():
                moves.append((Movement(ingredient=kitchen.items[pk], kind='sale', quantity=-quantity, unit_cost=kitchen.unit_cost(pk), note='Consumo del día'), closed - timedelta(hours=2)))
            if back % 3 == 0:
                item = rng.choice([i for i in kitchen.items.values() if i.name in ('Tomate', 'Palta', 'Lechuga', 'Salmón')])
                moves.append((Movement(ingredient=item, kind='waste', quantity=-(2 if item.unit == 'un' else 600), unit_cost=item.cost, reason=rng.choice(['expired', 'cooking', 'broken', 'staff']), responsible=users[rng.choice(['tomas', 'ines'])]), closed - timedelta(hours=3)))
            for name, start, end in (('diego', 11, 20), ('camila', 15, 24), ('tomas', 11, 20), ('ines', 15, 24), ('bruno', 16, 24), ('clara', 14, 23)):
                if (day.weekday() + len(name)) % 7 < 5:
                    shifts.append(Shift(user=users[name], start=at(day, start), end=at(day, end)))
        SaleLine.objects.bulk_create(sale_lines)
        Payment.objects.bulk_create(payments)
        Shift.objects.bulk_create(shifts)
        stamped = Movement.objects.bulk_create([m for m, _ in moves])
        for row, (_, when) in zip(stamped, moves):
            row.at = when
        Movement.objects.bulk_update(stamped, ['at'], batch_size=300)
        Customer.objects.bulk_update(customers, ['points'])
        for (day, method), amount in deposits.items():
            if (today - day).days > 1:
                Deposit.objects.create(method=method, sales_date=day, date=day + timedelta(days=1), amount=amount - (12500 if (today - day).days == 4 and method == 'card' else 0), reference='Abono')

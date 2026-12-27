import json
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.core.base_data import ensure_base
from apps.core.models import Config, Staff
from apps.menu.models import Category, Picture, Product, Station
from apps.purchasing.models import PricePoint, Supplier
from apps.purchasing.taxes import key_for
from apps.salon.models import Room, Table
from apps.stock.models import Ingredient, Movement, RecipeLine, Warehouse
from apps.stock.services import move, refresh_availability

EMPLOYMENT = {'completa': 'full', 'parcial': 'part', 'temporal': 'temp'}
GRANTS = {'can_manage_cash': 'cash', 'can_apply_discounts': 'void', 'can_manage_prices': 'menu', 'can_view_reports': 'finance'}
ROLES = {'ADMIN': 'ADMIN', 'MOZO': 'GARZON', 'COCINA': 'COCINA', 'CAJA': 'CAJA'}
UNITS = {'g': ('g', 1), 'gr': ('g', 1), 'kg': ('g', 1000), 'ml': ('ml', 1), 'cc': ('ml', 1), 'l': ('ml', 1000), 'lt': ('ml', 1000)}


class Command(BaseCommand):
    help = 'Importa usuarios, salones, carta, recetas, insumos y stock desde la base de gastro_app (solo lectura).'

    def add_arguments(self, parser):
        parser.add_argument('origen', help='Ruta al db.sqlite3 de gastro_app')
        parser.add_argument('--completar', action='store_true', help='Sobre una base ya importada: rellena solo los datos que estén vacíos')

    @transaction.atomic
    def handle(self, origen, completar=False, **options):
        path = Path(origen).expanduser().resolve()
        self.media = path.parent / 'media'
        if not path.is_file():
            raise CommandError(f'No existe {path}')
        if not completar and (Product.objects.exists() or Table.objects.exists()):
            raise CommandError('Esta base ya tiene datos. La importación solo corre sobre una base nueva.')
        old = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        old.row_factory = sqlite3.Row
        rows = lambda sql: old.execute(sql).fetchall()
        if completar:
            self.details(rows)
            old.close()
            self.stdout.write(self.style.SUCCESS('Datos complementarios importados.'))
            return
        ensure_base()

        for r in rows('select u.*, p.role from auth_user u left join users_employeeprofile p on p.user_id = u.id'):
            user, _ = User.objects.get_or_create(username=r['username'], defaults={
                'password': r['password'], 'first_name': r['first_name'], 'last_name': r['last_name'], 'email': r['email'],
                'is_active': bool(r['is_active']), 'is_staff': bool(r['is_staff']), 'is_superuser': bool(r['is_superuser'])})
            role = 'ADMIN' if r['is_superuser'] else ROLES.get(r['role'], 'GARZON')
            Staff.objects.get_or_create(user=user, defaults={'role': role})

        rooms = {r['id']: Room.objects.create(name=r['name'], position=r['position']) for r in rows('select * from salon_salon')}
        for r in rows('select * from salon_restauranttable'):
            Table.objects.create(room=rooms[r['salon_id']], number=r['number'], shape=r['shape'], x=r['x'], y=r['y'], w=r['width'], h=r['height'], seats=r['capacity'])

        for r in rows('select * from purchasing_supplier'):
            Supplier.objects.get_or_create(name=r['name'][:120], defaults={'rut': (r['rut'] or '')[:12]})

        kitchen, bar = Warehouse.objects.get(name='Bodega cocina'), Warehouse.objects.get(name='Bodega barra')
        stock = {r['insumo_id']: Decimal(str(r['q'])) for r in rows('select insumo_id, sum(quantity) q from inventory_stockmovement group by 1')}
        items = {}
        for r in rows('select * from purchasing_insumo'):
            unit, factor = UNITS.get(r['measure_unit'].strip().lower(), ('un', 1))
            pack = Decimal(str(r['package_quantity'])) * factor or Decimal(1)
            item = Ingredient.objects.create(
                name=r['name'], unit=unit, warehouse=bar if r['category'] in ('beverages', 'spirits', 'beer', 'wines') else kitchen,
                pack_name=r['presentation_format'][:40], pack_qty=pack, min_stock=Decimal(str(r['min_stock'])) * pack)
            price = old.execute(
                "select l.unit_price, l.unit, e.supplier_id, e.issue_date from purchasing_expenseline l join purchasing_expense e on e.id = l.expense_id "
                "where l.insumo_id = ? and l.unit_price > 0 and e.status != 'voided' order by e.created_at desc limit 1", (r['id'],)).fetchone()
            if price and price['unit'].strip().lower() == r['presentation_format'].strip().lower():
                item.cost = Decimal(str(price['unit_price'])) / pack
                name = old.execute('select name from purchasing_supplier where id = ?', (price['supplier_id'],)).fetchone()['name']
                item.supplier = Supplier.objects.get(name=name[:120])
                item.save()
                PricePoint.objects.create(ingredient=item, supplier=item.supplier, unit_price=item.cost, at=price['issue_date'] or date.today())
            move(item, Movement.INITIAL, max(Decimal(0), stock.get(r['id'], Decimal(0))) * pack, note='Stock importado')
            items[r['id']] = (item, factor)

        categories = {r['id']: Category.objects.create(name=r['name'].capitalize(), position=i) for i, r in enumerate(rows('select * from menu_productcategory'))}
        hot, bar_station = Station.objects.get(name='Cocina caliente'), Station.objects.get(name='Barra')
        for r in rows('select * from menu_menuproduct'):
            drink = r['area'] == 'barra'
            product = Product.objects.create(
                name=r['name'][:1].upper() + r['name'][1:120], description=r['description'][:400], category=categories[r['category_id']], price=r['sale_price'],
                station=bar_station if drink else hot, course=0 if drink else 2, cook_minutes=5 if drink else 15,
                paused=not r['available'] and not r['stock_blocked'])
            for line in rows(f'select * from menu_productrecipeline where product_id = {int(r["id"])}'):
                item, factor = items[line['insumo_id']]
                RecipeLine.objects.create(product=product, ingredient=item, quantity=Decimal(str(line['quantity'])) * factor)
        public = old.execute('select restaurant_name, introduction from menu_publicmenusettings limit 1').fetchone()
        if public:
            config = Config.get()
            config.restaurant_name, config.welcome = public['restaurant_name'][:80], public['introduction'][:200]
            config.save()
        self.details(rows)
        refresh_availability()
        old.close()
        self.stdout.write(self.style.SUCCESS(
            f'Importado: {Staff.objects.count()} usuarios, {Table.objects.count()} mesas, {Product.objects.count()} productos, '
            f'{Ingredient.objects.count()} insumos y {Supplier.objects.count()} proveedores.'))

    def details(self, rows):
        """Ficha del personal, impuestos, categorías, datos bancarios y portada. Nunca pisa algo ya escrito."""
        def fill(obj, **values):
            changed = [k for k, v in values.items() if v and not getattr(obj, k)]
            for k in changed:
                setattr(obj, k, values[k])
            if changed:
                obj.save(update_fields=changed)

        for r in rows('select p.*, u.username from users_employeeprofile p join auth_user u on u.id = p.user_id'):
            staff = Staff.objects.filter(user__username=r['username']).first()
            if not staff:
                continue
            fill(staff, rut=(r['rut'] or '')[:12], birth_date=r['date_of_birth'], phone=(r['phone'] or '')[:20], address=(r['address'] or '')[:160], position=(r['position'] or '')[:80],
                 employment=EMPLOYMENT.get(r['employment_type'], ''), hired=r['hire_date'], emergency_name=(r['emergency_contact_name'] or '')[:100], emergency_phone=(r['emergency_contact_phone'] or '')[:20])
            if staff.role != 'ADMIN':  # los permisos extra concedidos antes se mantienen
                fill(staff, grants={cap: True for col, cap in GRANTS.items() if r[col] and cap not in Staff.CAPS.get(staff.role, set())})
        by_name = {}
        for r in rows('select * from purchasing_insumo'):
            item = by_name[r['id']] = Ingredient.objects.filter(name=r['name']).first()
            if not item:
                continue
            fill(item, sku=r['sku'] or '')
            keys = [k for k in (key_for(x) for x in self.rates(r)) if k]
            changed = {}
            if item.category == 'other' and r['category'] in dict(Ingredient.CATEGORIES):
                changed['category'] = r['category']
            if item.taxes == ['iva'] and keys:
                changed['taxes'] = list(dict.fromkeys(keys))
            Ingredient.objects.filter(pk=item.pk).update(**changed) if changed else None
        for r in rows('select * from purchasing_supplier'):
            supplier = Supplier.objects.filter(name=r['name'][:120]).first()
            if supplier:
                fill(supplier, bank=(r['bank_name'] or '')[:80], account_type=(r['bank_account_type'] or '')[:30], account_number=(r['bank_account'] or '')[:40],
                     pay_method={'transferencia': 'transfer', 'efectivo': 'cash'}.get((r['payment_method'] or '').strip().lower(), ''),
                     notes=' · '.join(x for x in (r['bank_alias'] and f"Alias: {r['bank_alias']}", r['payment_terms'], r['payment_method']) if x)[:300])
                supplier.items.add(*Ingredient.objects.filter(supplier=supplier))
        for r in rows('select name, track_stock, image from menu_menuproduct'):
            product = Product.objects.filter(name=r['name'][:1].upper() + r['name'][1:120]).first()
            if not product:
                continue
            if not r['track_stock']:
                Product.objects.filter(pk=product.pk).update(track_stock=False)
            self.copy(r['image'], product, 'image')
        for r in rows('select * from menu_publicmenusettings limit 1'):
            fill(Config.get(), headline=(r['headline'] or '')[:160], banner_title=(r['banner_title'] or '')[:120], banner_text=(r['banner_text'] or '')[:300], banner_on=bool(r['banner_enabled']))
            cover = Picture.objects.filter(kind=Picture.COVER).first() or Picture(kind=Picture.COVER)
            self.copy(r['background'], cover, 'image')

    def copy(self, name, obj, field):
        """Copia una imagen de gastro_app si el destino aún no tiene."""
        source = (self.media / name).resolve() if name else None
        if source and not getattr(obj, field) and source.is_relative_to(self.media) and source.is_file():
            with source.open('rb') as handle:
                getattr(obj, field).save(source.name, File(handle), save=True)

    @staticmethod
    def rates(row):
        """Tasas (0–1) del insumo, sea cual sea el formato en que quedaron guardadas."""
        try:
            saved = json.loads(row['default_taxes'] or '[]')
        except ValueError:
            saved = []
        found = [x.get('rate') if isinstance(x, dict) else x for x in saved if isinstance(x, (dict, int, float))] or [row['default_tax_rate']]
        out = [float(x) for x in found if x not in (None, '')]
        return [x / 100 if x > 1 else x for x in out]

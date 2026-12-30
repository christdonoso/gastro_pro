"""Mantenedores simples: una sola implementación para listar, guardar y eliminar catálogos."""
from django.db import models
from django.db.models import ManyToManyField

from apps.crm.models import Coupon, Customer
from apps.finance.models import Deposit
from apps.menu.models import Category, Modifier, ModifierGroup, Product, Promotion, Station, guess_course
from apps.purchasing.models import Bill, Supplier
from apps.salon.models import Room
from apps.stock.models import Ingredient, Warehouse
from apps.team.models import Checklist

from .http import api, need, to_date, to_dec, to_int, to_phone, to_text, to_time
from .models import Pulse

# nombre: (modelo, capacidad, campos editables, temas a refrescar)
REGISTRY = {
    'station': (Station, 'menu', 'name color position area', ('menu', 'kitchen')),
    'category': (Category, 'menu', 'name icon color position section i18n visible days start end', ('menu',)),
    'product': (Product, 'menu', 'name description category station price course cook_minutes allergens tags i18n bonus featured active track_stock groups', ('menu',)),
    'group': (ModifierGroup, 'menu', 'name min_choices max_choices', ('menu',)),
    'modifier': (Modifier, 'menu', 'group name price ingredient quantity', ('menu',)),
    'promotion': (Promotion, 'menu', 'name kind value days start end channel categories products active', ('menu',)),
    'warehouse': (Warehouse, 'stock', 'name', ('stock',)),
    'ingredient': (Ingredient, 'stock', 'name sku category taxes unit warehouse min_stock cost pack_name pack_qty supplier is_prep yield_qty shelf_days active', ('stock',)),
    'supplier': (Supplier, 'purchasing', 'name rut contact phone email lead_days terms_days active address bank account_type account_number account_email pay_method notes items', ('stock',)),
    'bill': (Bill, 'purchasing', 'kind center supplier order description number date due total monthly paid_at doc_type pay_method note', ('finance',)),
    'room': (Room, 'menu', 'name position channel', ('salon',)),
    'checklist': (Checklist, 'team', 'name moment items required active', ('team',)),
    'customer': (Customer, 'crm', 'name phone email birthday allergies notes marketing', ('crm',)),
    'coupon': (Coupon, 'crm', 'code kind value customer expires max_uses campaign', ('crm',)),
    'deposit': (Deposit, 'finance', 'method sales_date date amount reference', ('finance',)),
}


def row_dict(obj, fields):
    data = {'id': obj.pk}
    for name in fields:
        field = obj._meta.get_field(name)
        if isinstance(field, ManyToManyField):
            data[name] = [x.pk for x in getattr(obj, name).all()]
        else:
            data[name] = getattr(obj, field.attname)
    return data


def coerce(field, value):
    label = str(field.verbose_name).capitalize()
    if isinstance(field, models.ForeignKey):
        return to_int(value, label) if value not in (None, '') else None
    if isinstance(field, models.BooleanField):
        return value in (True, 'true', '1', 1, 'on')
    if isinstance(field, models.DecimalField):
        return to_dec(value, label) if field.model is not Modifier else signed(value, label)
    if isinstance(field, models.IntegerField):
        return to_int(value, label, -10**7 if field.model is Modifier else 0)
    if isinstance(field, models.DateField):
        return to_date(value, label)
    if isinstance(field, models.TimeField):
        return to_time(value, label) if value else None
    if isinstance(field, models.JSONField):
        if not isinstance(value, field.default):
            raise ValueError(f'{label}: formato inválido.')
        return value
    if field.name == 'phone':
        return to_phone(value)
    return to_text(value, label, field.max_length or 500)


def signed(value, label):
    text = str(value or 0).replace(',', '.')
    return -to_dec(text[1:], label) if text.startswith('-') else to_dec(text, label)


def entry(name):
    if name not in REGISTRY:
        raise ValueError('Mantenedor desconocido.')
    model, cap, fields, topics = REGISTRY[name]
    return model, cap, fields.split(), topics


@api()
def collection(request, data, name):
    model, cap, fields, topics = entry(name)
    need(request.user, cap)
    if request.method == 'GET':
        many = [f for f in fields if isinstance(model._meta.get_field(f), ManyToManyField)]
        rows = model.objects.filter(void_at=None) if name == 'bill' else model.objects.all()
        return {'rows': [row_dict(o, fields) for o in rows.prefetch_related(*many)[:2000]]}
    pk = data.get('id')
    obj = model.objects.get(pk=pk) if pk else model()
    if name == 'bill' and pk and obj.lines.exists():
        raise ValueError('Este documento tiene detalle: edítalo en Compras → Facturas.')
    many = {}
    for field_name in fields:
        if field_name not in data:
            continue
        field = model._meta.get_field(field_name)
        if isinstance(field, ManyToManyField):
            many[field_name] = [to_int(v, 'Selección') for v in data[field_name] or []]
        else:
            setattr(obj, field.attname, coerce(field, data[field_name]))
    if name == 'ingredient' and obj.sku and Ingredient.objects.filter(sku__iexact=obj.sku).exclude(pk=obj.pk).exists():
        raise ValueError(f'El código {obj.sku} ya lo usa otro insumo.')
    if name == 'product' and 'course' not in data and obj.station_id and obj.category_id:
        before = model.objects.select_related('station', 'category').filter(pk=pk).first() if pk else None
        if not before or before.course == guess_course(before.station, before.category):  # lo elegido a mano en otra versión se respeta
            obj.course = guess_course(obj.station, obj.category)
    obj.full_clean()
    obj.save()
    if name == 'ingredient' and not obj.sku:
        obj.sku = f'INS-{obj.pk:04}'
        obj.save(update_fields=['sku'])
    if name == 'product' and 'groups' in many:  # las variedades se agregan en la receta
        many['groups'] = list(ModifierGroup.objects.filter(pk__in=many['groups'], variety=False).values_list('pk', flat=True))
    for field_name, ids in many.items():
        getattr(obj, field_name).set(ids)
    if name in ('product', 'ingredient', 'modifier'):
        from apps.stock.services import refresh_availability
        refresh_availability()
    Pulse.bump(*topics)
    return row_dict(obj, fields)


@api(methods=('POST',))
def remove(request, data, name, pk):
    model, cap, _, topics = entry(name)
    need(request.user, cap)
    obj = model.objects.get(pk=pk)
    if name == 'room' and obj.tables.filter(orders__status__in=('open', 'bill')).exists():
        raise ValueError('El salón tiene mesas abiertas.')
    if name in ('ingredient', 'product') and getattr(obj, 'movements', None) and obj.movements.exists():
        raise ValueError('Tiene movimientos registrados. Desactívalo en su lugar.')
    if name == 'bill' and obj.lines.exists():
        raise ValueError('Este documento movió bodega. Anúlalo en Compras → Facturas.')
    if name == 'group' and obj.recipes.exists():
        raise ValueError(f'«{obj.name}» está en la receta de {obj.recipes.first().product.name}. Quítala de ahí primero.')
    if name == 'product' and obj.in_combos.exists():
        raise ValueError(f'Es parte del combo «{obj.in_combos.first().combo.product.name}». Quítalo de ahí primero.')
    obj.delete()
    Pulse.bump(*topics)

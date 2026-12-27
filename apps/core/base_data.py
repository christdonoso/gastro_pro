"""Estructura mínima que necesita cualquier local para partir."""
from apps.core.models import Config
from apps.menu.models import Station
from apps.salon.models import Register
from apps.stock.models import Warehouse
from apps.team.models import Checklist

STATIONS = [('Cocina caliente', '#EA580C'), ('Cocina fría', '#0891B2'), ('Barra', '#4F46E5'), ('Postres', '#DB2777')]
CHECKLISTS = [
    ('Apertura de cocina', 'open', [
        {'text': 'Cámara de refrigeración', 'type': 'temp', 'min': 0, 'max': 5}, {'text': 'Congelador', 'type': 'temp', 'min': -30, 'max': -18},
        {'text': 'Superficies y tablas sanitizadas', 'type': 'check'}, {'text': 'Vencimientos revisados y rotulados', 'type': 'check'},
        {'text': 'Lavamanos con jabón y papel', 'type': 'check'}]),
    ('Apertura de salón', 'open', [
        {'text': 'Mesas limpias y montadas', 'type': 'check'}, {'text': 'Baños limpios y abastecidos', 'type': 'check'}, {'text': 'Máquinas de pago con batería y papel', 'type': 'check'}]),
    ('Cierre de cocina', 'close', [
        {'text': 'Cámara de refrigeración', 'type': 'temp', 'min': 0, 'max': 5}, {'text': 'Congelador', 'type': 'temp', 'min': -30, 'max': -18},
        {'text': 'Alimentos tapados, rotulados y guardados', 'type': 'check'}, {'text': 'Gas y equipos apagados', 'type': 'check'}, {'text': 'Basura retirada', 'type': 'check'}]),
    ('Cierre de caja y seguridad', 'close', [
        {'text': 'Cierre de lote en máquinas de pago', 'type': 'check'}, {'text': 'Efectivo guardado en caja fuerte', 'type': 'check'}, {'text': 'Alarma, puertas y ventanas', 'type': 'check'}]),
]


def ensure_base():
    Config.get()
    Register.main()
    for i, (name, color) in enumerate(STATIONS):
        Station.objects.get_or_create(name=name, defaults={'color': color, 'position': i, 'area': 'barra' if name == 'Barra' else 'cocina'})
    for name in ('Bodega cocina', 'Bodega barra'):
        Warehouse.objects.get_or_create(name=name)
    if not Checklist.objects.exists():
        Checklist.objects.bulk_create([Checklist(name=n, moment=m, items=i) for n, m, i in CHECKLISTS])

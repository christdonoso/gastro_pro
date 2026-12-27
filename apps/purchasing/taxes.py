"""Impuestos chilenos aplicables a una compra. La clave se guarda en cada insumo y línea."""
TAXES = [
    ('iva', 'IVA 19%', 0.19), ('beb10', 'Bebidas sin azúcar 10%', 0.10), ('beb18', 'Bebidas azucaradas 18%', 0.18),
    ('vino', 'Vinos, cervezas y chichas 20,5%', 0.205), ('licor', 'Licores y destilados 31,5%', 0.315),
    *[(f'beb{n}', f'Bebidas analcohólicas {n}%', n / 100) for n in range(11, 18)],
]
RATES = {key: rate for key, _, rate in TAXES}


def key_for(rate):
    """Clave que corresponde a una tasa (para importar datos antiguos)."""
    return next((key for key, _, value in TAXES if abs(value - float(rate)) < 0.0001), None)


def clean(values):
    return [v for v in dict.fromkeys(values or []) if v in RATES]

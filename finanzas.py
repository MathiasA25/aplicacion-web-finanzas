import calendar
from datetime import date, datetime, time, timedelta

DIAS_ANO = 360
DIAS_MES = 30

# Cuántos días dura cada periodo
DIAS_PERIODO = {
    "Diaria": 1,
    "Quincenal": 15,
    "Mensual": 30,
    "Bimestral": 60,
    "Trimestral": 90,
    "Semestral": 180,
    "Anual": 360,
}

def a_tasa_efectiva(tipo_tasa, tasa_pct, periodo_tasa, capitalizacion=None):
    """Devuelve la tasa efectiva (en decimal) del mismo periodo en que se pactó.

    tipo_tasa: "Efectiva" o "Nominal"
    tasa_pct: la tasa en porcentaje (24 significa 24%)
    periodo_tasa: periodo de la tasa, por ejemplo "Anual" o "Mensual"
    capitalizacion: solo si es nominal, por ejemplo "Mensual"
    """
    tasa = tasa_pct / 100

    if tipo_tasa == "Efectiva":
        return tasa

    # Nominal: (1 + j/m)^m - 1, con m = capitalizaciones dentro del periodo
    m = DIAS_PERIODO[periodo_tasa] / DIAS_PERIODO[capitalizacion]
    return (1 + tasa / m) ** m - 1


def tasa_equivalente(tasa, dias_origen, dias_destino):
    """Convierte una tasa efectiva de un periodo a otro: (1+i)^(n2/n1) - 1."""
    return (1 + tasa) ** (dias_destino / dias_origen) - 1

def capitalizar_gracia(capital, tasa_diaria, dias_gracia):
    """Gracia total: los intereses de los días de gracia se suman al capital."""
    return capital * (1 + tasa_diaria) ** dias_gracia


def calcular_cuota(capital, tasa_mensual, n_cuotas):
    """Cuota fija del método francés vencido."""
    if tasa_mensual == 0:
        return capital / n_cuotas
    factor = (1 + tasa_mensual) ** n_cuotas
    return capital * (tasa_mensual * factor) / (factor - 1)

def agregar_meses(fecha, meses):
    """Suma meses a una fecha, ajustando el día si el mes es más corto."""
    total = fecha.month - 1 + meses
    anio = fecha.year + total // 12
    mes = total % 12 + 1
    dia = min(fecha.day, calendar.monthrange(anio, mes)[1])
    return date(anio, mes, dia)


def generar_cronograma(capital, tasa_mensual, n_cuotas, fecha_fin_gracia):
    """Tabla de amortización del método francés vencido."""
    capital = round(capital, 2)
    cuota_fija = round(calcular_cuota(capital, tasa_mensual, n_cuotas), 2)

    cronograma = []
    saldo_inicial = capital

    for k in range(1, n_cuotas + 1):
        interes = round(saldo_inicial * tasa_mensual, 2)

        if k == n_cuotas:
            # Última cuota: cancela todo el saldo que queda
            amortizacion = saldo_inicial
            cuota = round(amortizacion + interes, 2)
        else:
            amortizacion = round(cuota_fija - interes, 2)
            cuota = cuota_fija

        saldo_final = round(saldo_inicial - amortizacion, 2)

        cronograma.append({
            "cuota": k,
            "vencimiento": agregar_meses(fecha_fin_gracia, k),
            "saldo_inicial": saldo_inicial,
            "importe": cuota,
            "interes": interes,
            "amortizacion": amortizacion,
            "saldo": saldo_final,
        })
        saldo_inicial = saldo_final

    return cronograma

def calcular_interes_compra(monto, tasa_diaria, dias):
    """Interés compensatorio de una compra a fin de mes: P[(1+id)^d - 1]."""
    return round(monto * ((1 + tasa_diaria) ** dias - 1), 2)


def calcular_mora(monto_vencido, fecha_vencimiento, fecha_pago_real, tasa_mora_diaria):
    """Devuelve (dias_mora, interes_moratorio). Sin atraso devuelve (0, 0.0)."""
    if fecha_pago_real is None:
        return 0, 0.0

    dias_mora = max(0, (fecha_pago_real - fecha_vencimiento).days)
    if dias_mora == 0:
        return 0, 0.0

    interes = round(monto_vencido * ((1 + tasa_mora_diaria) ** dias_mora - 1), 2)
    return dias_mora, interes


def calcular_pago_fin_de_mes(monto, tasa_diaria, tasa_mora_diaria,
                             fecha_compra, fecha_vencimiento, fecha_pago_real=None):
    """Compra a pagar en un solo pago: interés hasta el vencimiento + mora si hay atraso."""
    dias_transcurridos = (fecha_vencimiento - fecha_compra).days
    interes_compra = calcular_interes_compra(monto, tasa_diaria, dias_transcurridos)
    monto_al_vencimiento = round(monto + interes_compra, 2)

    dias_mora, interes_moratorio = calcular_mora(
        monto_al_vencimiento, fecha_vencimiento, fecha_pago_real, tasa_mora_diaria
    )

    return {
        "dias_transcurridos": dias_transcurridos,
        "interes_compra": interes_compra,
        "monto_al_vencimiento": monto_al_vencimiento,
        "dias_mora": dias_mora,
        "interes_moratorio": interes_moratorio,
        "deuda_total": round(monto_al_vencimiento + interes_moratorio, 2),
    }

def ultimo_dia_del_mes(anio, mes):
    return calendar.monthrange(anio, mes)[1]

def _a_time(valor_hora):
    if isinstance(valor_hora, time):
        return valor_hora
    if isinstance(valor_hora, timedelta):
        total_segundos = int(valor_hora.total_seconds()) % 86400
        horas = total_segundos // 3600
        minutos = (total_segundos % 3600) // 60
        segundos = total_segundos % 60
        return time(horas, minutos, segundos)
    if isinstance(valor_hora, str):
        return time.fromisoformat(valor_hora)
    raise TypeError(f"hora_corte no soportada: {type(valor_hora).__name__}")

def determinar_fecha_vencimiento(fecha_compra, dia_corte, dia_pago,
                                 hora_corte=time(23, 59, 59)):
    """fecha_compra es un datetime. Devuelve la fecha (date) en que vence la compra."""
    anio, mes = fecha_compra.year, fecha_compra.month
    hora_corte_valida = _a_time(hora_corte)

    # Corte de este mes, con su hora
    dia = min(dia_corte, ultimo_dia_del_mes(anio, mes))
    corte = datetime.combine(date(anio, mes, dia), hora_corte_valida)

    # Antes del corte: este mes. Después: el mes siguiente.
    primer_dia_mes = date(anio, mes, 1)
    if fecha_compra <= corte:
        mes_base = primer_dia_mes
    else:
        mes_base = agregar_meses(primer_dia_mes, 1)

    dia_venc = min(dia_pago, ultimo_dia_del_mes(mes_base.year, mes_base.month))
    return date(mes_base.year, mes_base.month, dia_venc)

def tasas_diaria_y_mensual(tipo_tasa, tasa_pct, periodo_tasa, capitalizacion=None):
    """Devuelve (tasa_diaria, tasa_mensual) a partir de las condiciones pactadas."""
    tasa = a_tasa_efectiva(tipo_tasa, tasa_pct, periodo_tasa, capitalizacion)
    dias = DIAS_PERIODO[periodo_tasa]
    return tasa_equivalente(tasa, dias, 1), tasa_equivalente(tasa, dias, DIAS_MES)

# Topes referenciales del BCRP (Circular 0008-2021), vigentes 01/11/2026 - 30/04/2027
TOPES_TEA_PCT = {
    "PEN": 114.68,
    "USD": 103.14,
}
FACTOR_TOPE_MORATORIO = 0.15  # 15% del tope compensatorio máximo

def a_tea_porcentaje(tipo_tasa, tasa_pct, periodo_tasa, capitalizacion=None):
    """Convierte una tasa ingresada (%) a su TEA equivalente (%) en base DIAS_ANO."""
    if tasa_pct < 0:
        raise ValueError("La tasa no puede ser negativa.")
    if periodo_tasa not in DIAS_PERIODO:
        raise ValueError("Periodo de tasa no válido.")
    if tipo_tasa == "Nominal":
        if not capitalizacion:
            raise ValueError("Falta la capitalización para la tasa nominal.")
        if capitalizacion not in DIAS_PERIODO:
            raise ValueError("Capitalización no válida.")

    tasa_periodo = a_tasa_efectiva(tipo_tasa, tasa_pct, periodo_tasa, capitalizacion)
    tea_decimal = tasa_equivalente(tasa_periodo, DIAS_PERIODO[periodo_tasa], DIAS_ANO)
    return round(tea_decimal * 100, 6)


def validar_tope_tasa(moneda, tipo_tasa, tasa_pct, periodo_tasa,
                      capitalizacion=None, tipo_interes="compensatoria"):
    """Devuelve un mensaje de error si la tasa supera el tope vigente; si no, None."""
    tope = TOPES_TEA_PCT.get(moneda, TOPES_TEA_PCT["PEN"])
    if tipo_interes == "moratoria":
        tope = round(tope * FACTOR_TOPE_MORATORIO, 2)

    tea_pct = a_tea_porcentaje(tipo_tasa, tasa_pct, periodo_tasa, capitalizacion)
    if tea_pct > tope:
        return (
            f"La tasa {tipo_interes} equivale a {tea_pct:.2f}% TEA y supera "
            f"el tope máximo vigente de {tope:.2f}% TEA para {moneda}."
        )
    return None

if __name__ == "__main__":
    tea = a_tasa_efectiva("Efectiva", 24, "Anual")
    tasa_diaria = tasa_equivalente(tea, DIAS_ANO, 1)
    tasa_mensual = tasa_equivalente(tea, DIAS_ANO, DIAS_MES)

    print("--- Caso 1: cuotas ---")
    capital_financiado = capitalizar_gracia(1000, tasa_diaria, 11)
    tabla = generar_cronograma(capital_financiado, tasa_mensual, 3, date(2026, 9, 26))
    for fila in tabla:
        print(fila["cuota"], fila["vencimiento"], fila["saldo_inicial"],
              fila["importe"], fila["interes"], fila["amortizacion"], fila["saldo"])

    print("--- Caso 2: fin de mes y mora ---")
    tasa_mora_diaria = tasa_equivalente(0.12, DIAS_ANO, 1)
    resultado = calcular_pago_fin_de_mes(
        500, tasa_diaria, tasa_mora_diaria,
        date(2026, 9, 10), date(2026, 9, 26), date(2026, 10, 1)
    )
    for clave, valor in resultado.items():
        print(clave, valor)
    print("--- Fecha de vencimiento (corte día 20, pago día 26) ---")
    print(determinar_fecha_vencimiento(datetime(2026, 9, 15, 12, 0), 20, 26))
    print(determinar_fecha_vencimiento(datetime(2026, 9, 25, 10, 0), 20, 26))
    print(determinar_fecha_vencimiento(datetime(2026, 9, 30, 12, 30), 20, 26))
    print(determinar_fecha_vencimiento(datetime(2026, 9, 20, 23, 59, 59), 20, 26))
    print(determinar_fecha_vencimiento(datetime(2026, 9, 21, 0, 0), 20, 26))


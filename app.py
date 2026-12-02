import os
import re
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import check_password_hash, generate_password_hash
from db import obtener_conexion
from functools import wraps
from datetime import date, datetime
import secrets
import finanzas

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "clave-solo-para-desarrollo")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024  # imágenes de hasta 2 MB


def login_requerido(roles):
    """Deja pasar solo a usuarios con sesión y con uno de los roles indicados."""
    def decorador(funcion):
        @wraps(funcion)
        def envoltura(*args, **kwargs):
            if "id_usuario" not in session:
                return redirect(url_for("login"))
            if session["rol"] not in roles:
                return redirect(url_for("inicio"))
            return funcion(*args, **kwargs)
        return envoltura
    return decorador


def validar_tasas(f):
    """Valida tasa compensatoria y moratoria del formulario de cliente."""
    try:
        return (
            finanzas.validar_tope_tasa(
                f["moneda"],
                f["tipo_tasa"],
                float(f["tasa_interes"]),
                f["periodo_tasa"],
                f.get("capitalizacion") or None,
                "compensatoria",
            )
            or finanzas.validar_tope_tasa(
                f["moneda"],
                f["tipo_tasa_moratoria"],
                float(f["tasa_moratoria"]),
                f["periodo_tasa_moratoria"],
                f.get("capitalizacion_mora") or None,
                "moratoria",
            )
        )
    except ValueError as e:
        return str(e)


def validar_datos_contacto(f):
    """Valida formato y longitud de documento (DNI/CE) y teléfono."""
    doc = (f.get("documento_cliente") or "").strip()
    if not (re.fullmatch(r"\d{8}", doc) or re.fullmatch(r"[A-Za-z0-9]{9,12}", doc)):
        return "El documento debe ser un DNI de 8 dígitos o un CE de 9 a 12 caracteres."

    tel = (f.get("telefono_cliente") or "").strip()
    if tel:
        if not re.fullmatch(r"\d{7,9}", tel):
            return "El teléfono debe tener entre 7 y 9 dígitos numéricos (ej. 9 dígitos para celular)."

    return None


@app.route("/")
def raiz():
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None

    if request.method == "POST":
        usuario = request.form["usuario"]
        clave = request.form["contrasena"]

        conexion = obtener_conexion()
        cur = conexion.cursor(dictionary=True)
        try:
            cur.execute(
                "SELECT u.id_usuario, u.contrasena_hash, u.rol, u.id_tienda, "
                "t.nombre_comercial, t.estado AS estado_tienda "
                "FROM Usuario u LEFT JOIN Tienda t ON t.id_tienda = u.id_tienda "
                "WHERE u.usuario = %s",
                (usuario,),
            )
            fila = cur.fetchone()
        finally:
            cur.close()
            conexion.close()

        if fila and check_password_hash(fila["contrasena_hash"], clave):
            if fila["estado_tienda"] == "Inactiva":
                error = "El negocio está dado de baja. Contacta al administrador de la plataforma."
            else:
                session["id_usuario"] = fila["id_usuario"]
                session["usuario"] = usuario
                session["rol"] = fila["rol"]
                session["id_tienda"] = fila["id_tienda"]
                session["nombre_tienda"] = fila["nombre_comercial"]
                return redirect(url_for("inicio"))
        else:
            error = "Usuario o contraseña incorrectos"

    return render_template("login.html", error=error)


@app.route("/inicio")
def inicio():
    if "id_usuario" not in session:
        return redirect(url_for("login"))
    if session["rol"] == "NEGOCIO":
        return redirect(url_for("clientes"))
    if session["rol"] == "CLIENTE":
        return redirect(url_for("mi_cuenta"))
    if session["rol"] == "SISTEMA":
        return redirect(url_for("tiendas"))
    return render_template("inicio.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/clientes")
@login_requerido(["NEGOCIO"])
def clientes():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT c.id_cliente, c.nombre_cliente, c.documento_cliente, c.estado,
                   cc.moneda, cc.limite_credito, cc.tasa_interes, cc.periodo_tasa
            FROM Cliente c
            LEFT JOIN Configuracion_Credito cc ON cc.id_cliente = c.id_cliente
            WHERE c.id_tienda = %s
            ORDER BY c.nombre_cliente
        """, (session["id_tienda"],))
        lista = cur.fetchall()

        hoy = date.today()
        deudas = {}
        for c in lista:
            ciclos, _ = ciclos_pendientes(cur, c["id_cliente"], session["id_tienda"], hoy)
            cuotas = cuotas_pendientes(cur, c["id_cliente"], session["id_tienda"], hoy)
            todas = ciclos + cuotas
            deudas[c["id_cliente"]] = {
                "total": round(sum(d["total"] for d in todas), 2),
                "mora": any(d["dias_mora"] > 0 for d in todas),
            }
    finally:
        cur.close()
        conexion.close()

    aviso = session.pop("aviso_clave", None)
    return render_template("clientes.html", clientes=lista, deudas=deudas, aviso=aviso)


@app.route("/clientes/nuevo", methods=["GET", "POST"])
@login_requerido(["NEGOCIO"])
def cliente_nuevo():
    error = None

    if request.method == "POST":
        f = request.form
        error = validar_datos_contacto(f) or validar_tasas(f)

        if not error:
            conexion = obtener_conexion()
            cur = conexion.cursor(dictionary=True)
            try:
                cur.execute("SELECT COUNT(*) AS total FROM Usuario WHERE usuario = %s", (f["usuario"],))
                if cur.fetchone()["total"] > 0:
                    error = "Ese usuario de consulta ya existe, elige otro"
                else:
                    clave_temporal = secrets.token_urlsafe(6)

                    cur.execute("""
                        INSERT INTO Usuario (usuario, contrasena_hash, rol, id_tienda)
                        VALUES (%s, %s, 'CLIENTE', %s)
                    """, (f["usuario"], generate_password_hash(clave_temporal), session["id_tienda"]))
                    id_usuario = cur.lastrowid

                    cur.execute("""
                        INSERT INTO Cliente (nombre_cliente, documento_cliente, telefono_cliente,
                                             correo_cliente, direccion_cliente, id_tienda, id_usuario)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, (
                        f["nombre_cliente"], f["documento_cliente"],
                        f["telefono_cliente"] or None, f["correo_cliente"] or None,
                        f["direccion_cliente"] or None, session["id_tienda"], id_usuario
                    ))
                    id_cliente = cur.lastrowid

                    hora_corte = datetime.strptime(f["hora_corte"], "%H:%M").time()
                    cur.execute("""
                        INSERT INTO Configuracion_Credito (moneda, limite_credito, plazo_maximo,
                            tipo_tasa, tasa_interes, periodo_tasa, capitalizacion,
                            dia_corte, hora_corte, dia_pago, id_cliente)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        f["moneda"], float(f["limite_credito"]), int(f["plazo_maximo"]),
                        f["tipo_tasa"], float(f["tasa_interes"]), f["periodo_tasa"],
                        f["capitalizacion"] or None, int(f["dia_corte"]), hora_corte,
                        int(f["dia_pago"]), id_cliente
                    ))

                    cur.execute("""
                        INSERT INTO Configuracion_Mora (tipo_tasa_moratoria, tasa_moratoria,
                            periodo_tasa, capitalizacion, id_cliente)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        f["tipo_tasa_moratoria"], float(f["tasa_moratoria"]),
                        f["periodo_tasa_moratoria"], f["capitalizacion_mora"] or None, id_cliente
                    ))

                    conexion.commit()
                    session["aviso_clave"] = {"usuario": f["usuario"], "clave": clave_temporal}
                    return redirect(url_for("clientes"))
            except Exception as e:
                conexion.rollback()
                error = f"No se pudo guardar el cliente: {e}"
            finally:
                cur.close()
                conexion.close()

    return render_template("cliente_form.html", error=error, f=request.form)


@app.route("/compras/nueva", methods=["GET", "POST"])
@login_requerido(["NEGOCIO"])
def compra_nueva():
    error = None
    lista_clientes, lista_productos = [], []

    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT id_cliente, nombre_cliente FROM Cliente
            WHERE id_tienda = %s AND estado = 'Activo' ORDER BY nombre_cliente
        """, (session["id_tienda"],))
        lista_clientes = cur.fetchall()

        cur.execute("""
            SELECT id_producto, nombre, unidad_medida, precio_credito, modalidad_permitida
            FROM Producto_Servicio
            WHERE id_tienda = %s AND estado = 'Activo' ORDER BY nombre
        """, (session["id_tienda"],))
        lista_productos = cur.fetchall()

        if request.method == "POST":
            f = request.form
            id_cliente = int(f["id_cliente"])
            modalidad = f["modalidad"]
            n_cuotas = int(f.get("n_cuotas") or 0)
            fecha_compra = datetime.strptime(f["fecha_compra"], "%Y-%m-%dT%H:%M")

            cur.execute("""
                SELECT cc.moneda, cc.limite_credito, cc.plazo_maximo, cc.tipo_tasa,
                       cc.tasa_interes, cc.periodo_tasa, cc.capitalizacion,
                       cc.dia_corte, cc.hora_corte, cc.dia_pago
                FROM Configuracion_Credito cc
                JOIN Cliente c ON c.id_cliente = cc.id_cliente
                WHERE c.id_cliente = %s AND c.id_tienda = %s AND c.estado = 'Activo'
            """, (id_cliente, session["id_tienda"]))
            cfg = cur.fetchone()

            items = []
            for p in lista_productos:
                cantidad = float(f.get(f"cant_{p['id_producto']}") or 0)
                if cantidad > 0:
                    items.append((p, cantidad, round(float(p["precio_credito"]) * cantidad, 2)))
            total = round(sum(i[2] for i in items), 2)

            if cfg is None:
                error = "El cliente no tiene condiciones de crédito"
            elif not items:
                error = "Agrega al menos un producto con cantidad mayor a cero"
            elif modalidad == "CUOTAS" and any(i[0]["modalidad_permitida"] != "AMBAS" for i in items):
                error = "Hay productos que solo se pueden vender con pago a fin de mes"
            elif modalidad == "CUOTAS" and not (1 <= n_cuotas <= cfg["plazo_maximo"]):
                error = f"El número de cuotas debe estar entre 1 y {cfg['plazo_maximo']} (plazo máximo del cliente)"
            else:
                cur.execute("""
                    SELECT COALESCE(SUM(
                        CASE
                            WHEN co.modalidad_pago = 'CUOTAS' AND COALESCE(p.pendiente, 0) < co.monto_compra
                                THEN COALESCE(p.pendiente, 0)
                            ELSE co.monto_compra
                        END
                    ), 0) AS deuda_actual
                    FROM Compra_Credito co
                    LEFT JOIN (
                        SELECT id_compra, COALESCE(SUM(amortizacion), 0) AS pendiente
                        FROM Cronograma_Cuotas
                        WHERE estado = 'Pendiente'
                        GROUP BY id_compra
                    ) p ON p.id_compra = co.id_compra
                    WHERE co.id_cliente = %s AND co.estado_credito <> 'Cancelado'
                """, (id_cliente,))
                deuda_actual = float(cur.fetchone()["deuda_actual"])
                limite = float(cfg["limite_credito"])

                if deuda_actual + total > limite:
                    error = (
                        f"Compra rechazada: la deuda actual ({deuda_actual:.2f}) más esta compra "
                        f"({total:.2f}) supera el límite de {limite:.2f}"
                    )
                else:
                    vencimiento = finanzas.determinar_fecha_vencimiento(
                        fecha_compra, cfg["dia_corte"], cfg["dia_pago"], cfg["hora_corte"]
                    )
                    plazo = n_cuotas if modalidad == "CUOTAS" else 0
                    descripcion = ", ".join(f"{p['nombre']} x{cant:g}" for p, cant, _ in items)[:200]

                    cur.execute("""
                        INSERT INTO Compra_Credito (fecha_compra, descripcion_compra, monto_compra,
                            tipo_moneda, modalidad_pago, plazo_credito, fecha_vencimiento, id_cliente)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        fecha_compra, descripcion, total, cfg["moneda"], modalidad,
                        plazo, vencimiento, id_cliente
                    ))
                    id_compra = cur.lastrowid

                    for p, cantidad, subtotal in items:
                        cur.execute("""
                            INSERT INTO Detalle_Compra (cantidad, precio_credito, subtotal,
                                id_compra, id_producto)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (cantidad, float(p["precio_credito"]), subtotal, id_compra, p["id_producto"]))

                    mensaje = (
                        f"Compra registrada por {cfg['moneda']} {total:.2f}. "
                        f"Vence el {vencimiento.strftime('%d/%m/%Y')}."
                    )

                    if modalidad == "CUOTAS":
                        tasa_diaria, tasa_mensual = finanzas.tasas_diaria_y_mensual(
                            cfg["tipo_tasa"], float(cfg["tasa_interes"]),
                            cfg["periodo_tasa"], cfg["capitalizacion"]
                        )
                        dias_gracia = (vencimiento - fecha_compra.date()).days
                        capital = finanzas.capitalizar_gracia(total, tasa_diaria, dias_gracia)
                        cronograma = finanzas.generar_cronograma(capital, tasa_mensual, n_cuotas, vencimiento)

                        for fila in cronograma:
                            cur.execute("""
                                INSERT INTO Cronograma_Cuotas (numero_cuota, vencimiento, saldo_inicial,
                                    importe, interes, amortizacion, saldo, id_compra)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            """, (
                                fila["cuota"], fila["vencimiento"], fila["saldo_inicial"],
                                fila["importe"], fila["interes"], fila["amortizacion"],
                                fila["saldo"], id_compra
                            ))
                        mensaje += f" Se generó el cronograma de {n_cuotas} cuotas."

                    conexion.commit()
                    flash(mensaje)
                    return redirect(url_for("compra_nueva"))
    except Exception as e:
        conexion.rollback()
        error = f"No se pudo registrar la compra: {e}"
    finally:
        cur.close()
        conexion.close()

    ahora = datetime.now().strftime("%Y-%m-%dT%H:%M")
    return render_template(
        "compra_nueva.html", error=error, f=request.form, ahora=ahora,
        clientes=lista_clientes, productos=lista_productos
    )


def ciclos_pendientes(cur, id_cliente, id_tienda, fecha_ref):
    """Compras a fin de mes pendientes de un cliente, agrupadas por vencimiento,
    con intereses y mora calculados a fecha_ref. Devuelve (ciclos, moneda)."""
    cur.execute("""
        SELECT cc.moneda, cc.tipo_tasa, cc.tasa_interes, cc.periodo_tasa, cc.capitalizacion,
               cm.tipo_tasa_moratoria, cm.tasa_moratoria,
               cm.periodo_tasa AS periodo_mora, cm.capitalizacion AS cap_mora
        FROM Cliente c
        JOIN Configuracion_Credito cc ON cc.id_cliente = c.id_cliente
        JOIN Configuracion_Mora cm ON cm.id_cliente = c.id_cliente
        WHERE c.id_cliente = %s AND c.id_tienda = %s
    """, (id_cliente, id_tienda))
    cfg = cur.fetchone()
    if cfg is None:
        return [], "PEN"

    tasa_diaria, _ = finanzas.tasas_diaria_y_mensual(
        cfg["tipo_tasa"], float(cfg["tasa_interes"]), cfg["periodo_tasa"], cfg["capitalizacion"]
    )
    tasa_mora_diaria, _ = finanzas.tasas_diaria_y_mensual(
        cfg["tipo_tasa_moratoria"], float(cfg["tasa_moratoria"]), cfg["periodo_mora"], cfg["cap_mora"]
    )

    cur.execute("""
        SELECT id_compra, fecha_compra, monto_compra, fecha_vencimiento
        FROM Compra_Credito
        WHERE id_cliente = %s AND modalidad_pago = 'FIN_DE_MES'
              AND estado_credito <> 'Cancelado'
        ORDER BY fecha_vencimiento, fecha_compra
    """, (id_cliente,))

    por_vencimiento = {}
    for c in cur.fetchall():
        fecha_compra_dt = c["fecha_compra"] if isinstance(c["fecha_compra"], datetime) else datetime.fromisoformat(str(c["fecha_compra"]))
        fecha_venc = c["fecha_vencimiento"] if isinstance(c["fecha_vencimiento"], date) else date.fromisoformat(str(c["fecha_vencimiento"]))
        dias = (fecha_venc - fecha_compra_dt.date()).days
        monto = float(c["monto_compra"])
        interes = finanzas.calcular_interes_compra(monto, tasa_diaria, dias)
        por_vencimiento.setdefault(fecha_venc, []).append({
            "id_compra": c["id_compra"],
            "fecha": fecha_compra_dt,
            "capital": monto,
            "dias": dias,
            "interes": interes,
        })

    ciclos = []
    for venc, filas in por_vencimiento.items():
        capital = round(sum(x["capital"] for x in filas), 2)
        interes = round(sum(x["interes"] for x in filas), 2)
        al_vencimiento = round(capital + interes, 2)
        dias_mora, interes_mora = finanzas.calcular_mora(
            al_vencimiento, venc, fecha_ref, tasa_mora_diaria
        )
        ciclos.append({
            "vencimiento": venc,
            "compras": filas,
            "capital": capital,
            "interes": interes,
            "al_vencimiento": al_vencimiento,
            "dias_mora": dias_mora,
            "mora": interes_mora,
            "total": round(al_vencimiento + interes_mora, 2),
            "estado": "Vencido" if dias_mora > 0 else "Pendiente",
        })

    return ciclos, cfg["moneda"]


def cuotas_pendientes(cur, id_cliente, id_tienda, fecha_ref):
    """Próxima cuota pendiente de cada compra en cuotas del cliente, con su mora a fecha_ref."""
    cur.execute("""
        SELECT cm.tipo_tasa_moratoria, cm.tasa_moratoria, cm.periodo_tasa, cm.capitalizacion
        FROM Configuracion_Mora cm
        JOIN Cliente c ON c.id_cliente = cm.id_cliente
        WHERE c.id_cliente = %s AND c.id_tienda = %s
    """, (id_cliente, id_tienda))
    cm = cur.fetchone()
    if cm is None:
        return []
    tasa_mora_diaria, _ = finanzas.tasas_diaria_y_mensual(
        cm["tipo_tasa_moratoria"], float(cm["tasa_moratoria"]), cm["periodo_tasa"], cm["capitalizacion"]
    )

    cur.execute("""
        SELECT q.id_cuota, q.id_compra, q.numero_cuota, q.vencimiento,
               q.importe, q.interes, q.amortizacion, co.plazo_credito
        FROM Cronograma_Cuotas q
        JOIN Compra_Credito co ON co.id_compra = q.id_compra
        WHERE co.id_cliente = %s AND q.estado = 'Pendiente'
          AND q.numero_cuota = (
              SELECT MIN(q2.numero_cuota)
              FROM Cronograma_Cuotas q2
              WHERE q2.id_compra = q.id_compra AND q2.estado = 'Pendiente'
          )
        ORDER BY q.vencimiento
    """, (id_cliente,))

    resultado = []
    for q in cur.fetchall():
        importe = float(q["importe"])
        fecha_venc = q["vencimiento"] if isinstance(q["vencimiento"], date) else date.fromisoformat(str(q["vencimiento"]))
        dias_mora, mora = finanzas.calcular_mora(importe, fecha_venc, fecha_ref, tasa_mora_diaria)
        resultado.append({
            "clave": f"CU-{q['id_cuota']}",
            "id_cuota": q["id_cuota"],
            "id_compra": q["id_compra"],
            "numero_cuota": q["numero_cuota"],
            "titulo": f"Cuota {q['numero_cuota']} de {q['plazo_credito']} · CO-{q['id_compra']:03d} · vence el {fecha_venc.strftime('%d/%m/%Y')}",
            "detalle": f"la cuota {q['numero_cuota']} de la compra CO-{q['id_compra']:03d}",
            "vencimiento": fecha_venc,
            "capital": float(q["amortizacion"]),
            "interes": float(q["interes"]),
            "dias_mora": dias_mora,
            "mora": mora,
            "total": round(importe + mora, 2),
        })
    return resultado


@app.route("/estado-cuenta")
@login_requerido(["NEGOCIO"])
def estado_cuenta():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT id_cliente, nombre_cliente FROM Cliente
            WHERE id_tienda = %s ORDER BY nombre_cliente
        """, (session["id_tienda"],))
        lista_clientes = cur.fetchall()

        id_cliente = request.args.get("id_cliente", type=int)
        if id_cliente is None and lista_clientes:
            id_cliente = lista_clientes[0]["id_cliente"]

        hoy = date.today()
        ciclos, moneda = [], "PEN"
        if id_cliente:
            ciclos, moneda = ciclos_pendientes(cur, id_cliente, session["id_tienda"], hoy)
    finally:
        cur.close()
        conexion.close()

    return render_template(
        "estado_cuenta.html", clientes=lista_clientes,
        id_cliente=id_cliente, ciclos=ciclos, moneda=moneda, hoy=hoy
    )


@app.route("/cronogramas")
@login_requerido(["NEGOCIO"])
def cronogramas():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT id_cliente, nombre_cliente FROM Cliente
            WHERE id_tienda = %s ORDER BY nombre_cliente
        """, (session["id_tienda"],))
        lista_clientes = cur.fetchall()

        id_cliente = request.args.get("id_cliente", type=int)
        if id_cliente is None and lista_clientes:
            id_cliente = lista_clientes[0]["id_cliente"]
        id_compra = request.args.get("id_compra", type=int)

        compras, compra, cuotas, resumen = [], None, [], None

        if id_cliente:
            cur.execute("""
                SELECT co.id_compra, co.fecha_compra, co.monto_compra, co.plazo_credito,
                       co.fecha_vencimiento, co.tipo_moneda
                FROM Compra_Credito co
                JOIN Cliente c ON c.id_cliente = co.id_cliente
                WHERE co.id_cliente = %s AND c.id_tienda = %s AND co.modalidad_pago = 'CUOTAS'
                ORDER BY co.fecha_compra DESC
            """, (id_cliente, session["id_tienda"]))
            compras = cur.fetchall()

            if compras:
                compra = next((c for c in compras if c["id_compra"] == id_compra), compras[0])

                cur.execute("""
                    SELECT numero_cuota, vencimiento, saldo_inicial, importe, interes, amortizacion, saldo, estado
                    FROM Cronograma_Cuotas WHERE id_compra = %s ORDER BY numero_cuota
                """, (compra["id_compra"],))
                cuotas = cur.fetchall()

                cur.execute("""
                    SELECT tipo_tasa, tasa_interes, periodo_tasa, capitalizacion
                    FROM Configuracion_Credito WHERE id_cliente = %s
                """, (id_cliente,))
                cfg = cur.fetchone()

                if cuotas and cfg:
                    _, tasa_mensual = finanzas.tasas_diaria_y_mensual(
                        cfg["tipo_tasa"], float(cfg["tasa_interes"]),
                        cfg["periodo_tasa"], cfg["capitalizacion"]
                    )
                    fecha_compra_dt = (
                        compra["fecha_compra"]
                        if isinstance(compra["fecha_compra"], datetime)
                        else datetime.fromisoformat(str(compra["fecha_compra"]))
                    )
                    fecha_venc = (
                        compra["fecha_vencimiento"]
                        if isinstance(compra["fecha_vencimiento"], date)
                        else date.fromisoformat(str(compra["fecha_vencimiento"]))
                    )
                    resumen = {
                        "dias_gracia": (fecha_venc - fecha_compra_dt.date()).days,
                        "capital_gracia": float(cuotas[0]["saldo_inicial"]),
                        "cuota": float(cuotas[0]["importe"]),
                        "tasa_mensual": tasa_mensual * 100,
                    }
    finally:
        cur.close()
        conexion.close()

    return render_template(
        "cronogramas.html", clientes=lista_clientes, id_cliente=id_cliente,
        compras=compras, compra=compra, cuotas=cuotas, resumen=resumen
    )


@app.route("/pagos", methods=["GET", "POST"])
@login_requerido(["NEGOCIO"])
def pagos():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    error = None
    lista_clientes, deudas, deuda = [], [], None
    id_cliente, moneda = None, "PEN"
    hoy = date.today()
    fecha_pago = hoy
    try:
        cur.execute("""
            SELECT id_cliente, nombre_cliente FROM Cliente
            WHERE id_tienda = %s ORDER BY nombre_cliente
        """, (session["id_tienda"],))
        lista_clientes = cur.fetchall()

        datos = request.form if request.method == "POST" else request.args
        id_cliente = datos.get("id_cliente", type=int)
        if id_cliente is None and lista_clientes:
            id_cliente = lista_clientes[0]["id_cliente"]

        try:
            fecha_pago = datetime.strptime(datos.get("fecha_pago", ""), "%Y-%m-%d").date()
        except ValueError:
            fecha_pago = hoy

        if id_cliente:
            ciclos, moneda = ciclos_pendientes(cur, id_cliente, session["id_tienda"], fecha_pago)
            for c in ciclos:
                fecha_txt = c["vencimiento"].strftime("%d/%m/%Y")
                c["clave"] = "FM-" + c["vencimiento"].isoformat()
                c["titulo"] = f"Fin de mes · vence el {fecha_txt}"
                c["detalle"] = "las compras " + ", ".join(f"CO-{x['id_compra']:03d}" for x in c["compras"])
            deudas = ciclos + cuotas_pendientes(cur, id_cliente, session["id_tienda"], fecha_pago)
            deudas.sort(key=lambda d: d["vencimiento"])

        clave = datos.get("clave")
        deuda = next((d for d in deudas if d["clave"] == clave), None)
        if deuda is None and deudas:
            deuda = deudas[0]

        if request.method == "POST" and deuda:
            if fecha_pago > hoy:
                error = "La fecha de pago no puede ser futura"
            else:
                cur.execute("""
                    INSERT INTO Pago (fecha_pago, monto_capital, monto_interes, monto_mora,
                        monto_pagado, dias_mora, metodo_pago, referencia_operacion, id_cliente)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    fecha_pago, deuda["capital"], deuda["interes"], deuda["mora"],
                    deuda["total"], deuda["dias_mora"], request.form["metodo_pago"],
                    request.form.get("referencia") or None, id_cliente
                ))
                id_pago = cur.lastrowid

                if deuda["clave"].startswith("FM-"):
                    for x in deuda["compras"]:
                        cur.execute("""
                            UPDATE Compra_Credito SET estado_credito = 'Cancelado', id_pago = %s
                            WHERE id_compra = %s
                        """, (id_pago, x["id_compra"]))
                else:
                    cur.execute("""
                        UPDATE Cronograma_Cuotas SET estado = 'Pagada', id_pago = %s
                        WHERE id_cuota = %s
                    """, (id_pago, deuda["id_cuota"]))
                    cur.execute("""
                        SELECT COUNT(*) AS pendientes FROM Cronograma_Cuotas
                        WHERE id_compra = %s AND estado = 'Pendiente'
                    """, (deuda["id_compra"],))
                    if cur.fetchone()["pendientes"] == 0:
                        cur.execute("""
                            UPDATE Compra_Credito SET estado_credito = 'Cancelado'
                            WHERE id_compra = %s
                        """, (deuda["id_compra"],))

                conexion.commit()
                flash(f"Pago registrado por {moneda} {deuda['total']:.2f} ({deuda['detalle']}).")
                return redirect(url_for("pagos", id_cliente=id_cliente))
    except Exception as e:
        conexion.rollback()
        error = f"No se pudo registrar el pago: {e}"
        deudas, deuda = [], None
    finally:
        cur.close()
        conexion.close()

    return render_template(
        "pagos.html", error=error, clientes=lista_clientes,
        id_cliente=id_cliente, deudas=deudas, deuda=deuda,
        moneda=moneda, fecha_pago=fecha_pago, hoy=hoy
    )


@app.route("/mi-cuenta")
@login_requerido(["CLIENTE"])
def mi_cuenta():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT c.id_cliente, c.nombre_cliente, c.id_tienda, t.nombre_comercial
            FROM Cliente c JOIN Tienda t ON t.id_tienda = c.id_tienda
            WHERE c.id_usuario = %s
        """, (session["id_usuario"],))
        cliente = cur.fetchone()
        if cliente is None:
            return redirect(url_for("logout"))

        hoy = date.today()
        ciclos, moneda = ciclos_pendientes(cur, cliente["id_cliente"], cliente["id_tienda"], hoy)
        for c in ciclos:
            c["titulo"] = f"Compras a fin de mes · vence el {c['vencimiento'].strftime('%d/%m/%Y')}"
        cuotas = cuotas_pendientes(cur, cliente["id_cliente"], cliente["id_tienda"], hoy)
        deudas = sorted(ciclos + cuotas, key=lambda d: d["vencimiento"])

        total = round(sum(d["total"] for d in deudas), 2)
        proximo = deudas[0]["vencimiento"] if deudas else None
        max_mora = max((d["dias_mora"] for d in deudas), default=0)
        if not deudas:
            estado = "Sin deuda"
        elif max_mora > 0:
            estado = "Vencida"
        else:
            estado = "Al día"

        cur.execute("""
            SELECT id_compra, fecha_compra, monto_compra, modalidad_pago, estado_credito
            FROM Compra_Credito WHERE id_cliente = %s ORDER BY fecha_compra DESC
        """, (cliente["id_cliente"],))
        compras = cur.fetchall()

        cur.execute("""
            SELECT fecha_pago, monto_pagado, monto_mora, metodo_pago
            FROM Pago WHERE id_cliente = %s ORDER BY fecha_pago DESC, id_pago DESC
        """, (cliente["id_cliente"],))
        lista_pagos = cur.fetchall()
    finally:
        cur.close()
        conexion.close()

    return render_template(
        "mi_cuenta.html", cliente=cliente, moneda=moneda, deudas=deudas,
        total=total, proximo=proximo, max_mora=max_mora, estado=estado,
        compras=compras, pagos=lista_pagos
    )


EXTENSIONES_IMAGEN = {"png", "jpg", "jpeg", "webp", "gif"}


def guardar_imagen(archivo):
    """Guarda la imagen subida en static/productos y devuelve su ruta relativa (o None)."""
    if archivo is None or archivo.filename == "":
        return None
    extension = archivo.filename.rsplit(".", 1)[-1].lower() if "." in archivo.filename else ""
    if extension not in EXTENSIONES_IMAGEN:
        raise ValueError("La imagen debe ser PNG, JPG, WEBP o GIF")
    carpeta = os.path.join(app.static_folder, "productos")
    os.makedirs(carpeta, exist_ok=True)
    nombre = f"{secrets.token_hex(8)}.{extension}"
    archivo.save(os.path.join(carpeta, nombre))
    return f"productos/{nombre}"


@app.route("/productos")
@login_requerido(["NEGOCIO"])
def productos():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT id_producto, nombre, imagen, tipo, unidad_medida, precio_contado,
                   precio_credito, modalidad_permitida, estado
            FROM Producto_Servicio WHERE id_tienda = %s
            ORDER BY estado, nombre
        """, (session["id_tienda"],))
        lista = cur.fetchall()
    finally:
        cur.close()
        conexion.close()
    return render_template("productos.html", productos=lista)


@app.route("/productos/nuevo", methods=["GET", "POST"])
@app.route("/productos/<int:id_producto>/editar", methods=["GET", "POST"])
@login_requerido(["NEGOCIO"])
def producto_form(id_producto=None):
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    producto = None
    valores = {}
    error = None
    guardado = False

    try:
        if id_producto:
            cur.execute("""
                SELECT id_producto, nombre, imagen, descripcion, tipo, marca, proveedor,
                       unidad_medida, precio_contado, precio_credito, modalidad_permitida
                FROM Producto_Servicio WHERE id_producto = %s AND id_tienda = %s
            """, (id_producto, session["id_tienda"]))
            producto = cur.fetchone()
            if producto is None:
                abort(404)
            valores = {
                "nombre": producto["nombre"],
                "descripcion": producto["descripcion"] or "",
                "tipo": producto["tipo"],
                "marca": producto["marca"] or "",
                "proveedor": producto["proveedor"] or "",
                "unidad_medida": producto["unidad_medida"],
                "precio_contado": producto["precio_contado"],
                "precio_credito": producto["precio_credito"],
                "modalidad_permitida": producto["modalidad_permitida"],
            }

        if request.method == "POST":
            f = request.form
            valores = f
            try:
                if f["tipo"] not in ("Producto", "Servicio") or \
                   f["modalidad_permitida"] not in ("AMBAS", "FIN_DE_MES"):
                    raise ValueError("Datos inválidos en tipo o modalidad")
                precio_contado = float(f["precio_contado"])
                precio_credito = float(f["precio_credito"])
                if precio_contado < 0 or precio_credito < 0:
                    raise ValueError("Los precios no pueden ser negativos")

                nueva_imagen = guardar_imagen(request.files.get("imagen"))
                imagen = nueva_imagen or (producto["imagen"] if producto else None)

                datos = (
                    f["nombre"], imagen, f["descripcion"] or None, f["tipo"],
                    f["marca"] or None, f["proveedor"] or None, f["unidad_medida"],
                    precio_contado, precio_credito, f["modalidad_permitida"]
                )

                if producto:
                    cur.execute("""
                        UPDATE Producto_Servicio
                        SET nombre = %s, imagen = %s, descripcion = %s, tipo = %s, marca = %s,
                            proveedor = %s, unidad_medida = %s, precio_contado = %s,
                            precio_credito = %s, modalidad_permitida = %s
                        WHERE id_producto = %s AND id_tienda = %s
                    """, datos + (id_producto, session["id_tienda"]))
                else:
                    cur.execute("""
                        INSERT INTO Producto_Servicio (nombre, imagen, descripcion, tipo, marca,
                            proveedor, unidad_medida, precio_contado, precio_credito,
                            modalidad_permitida, id_tienda)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, datos + (session["id_tienda"],))
                conexion.commit()
                guardado = True
            except ValueError as e:
                error = str(e)
            except Exception as e:
                conexion.rollback()
                error = f"No se pudo guardar el producto: {e}"
    finally:
        cur.close()
        conexion.close()

    if guardado:
        flash("Producto guardado correctamente.")
        return redirect(url_for("productos"))
    return render_template("producto_form.html", error=error, producto=producto, v=valores)


@app.route("/productos/<int:id_producto>/estado", methods=["POST"])
@login_requerido(["NEGOCIO"])
def producto_estado(id_producto):
    conexion = obtener_conexion()
    cur = conexion.cursor()
    try:
        cur.execute("""
            UPDATE Producto_Servicio
            SET estado = CASE WHEN estado = 'Activo' THEN 'Inactivo' ELSE 'Activo' END
            WHERE id_producto = %s AND id_tienda = %s
        """, (id_producto, session["id_tienda"]))
        conexion.commit()
    finally:
        cur.close()
        conexion.close()
    return redirect(url_for("productos"))


@app.route("/clientes/<int:id_cliente>/editar", methods=["GET", "POST"])
@login_requerido(["NEGOCIO"])
def cliente_editar(id_cliente):
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT c.id_cliente, c.nombre_cliente, c.documento_cliente, c.telefono_cliente,
                   c.correo_cliente, c.direccion_cliente, c.estado, u.usuario,
                   cc.moneda, cc.limite_credito, cc.plazo_maximo, cc.tipo_tasa, cc.tasa_interes,
                   cc.periodo_tasa, cc.capitalizacion, cc.dia_corte, cc.hora_corte, cc.dia_pago,
                   cm.tipo_tasa_moratoria, cm.tasa_moratoria,
                   cm.periodo_tasa AS periodo_mora, cm.capitalizacion AS cap_mora
            FROM Cliente c
            LEFT JOIN Usuario u ON u.id_usuario = c.id_usuario
            JOIN Configuracion_Credito cc ON cc.id_cliente = c.id_cliente
            JOIN Configuracion_Mora cm ON cm.id_cliente = c.id_cliente
            WHERE c.id_cliente = %s AND c.id_tienda = %s
        """, (id_cliente, session["id_tienda"]))
        cliente = cur.fetchone()
        if cliente is None:
            abort(404)

        hora_corte_obj = cliente["hora_corte"]
        if hasattr(hora_corte_obj, "strftime"):
            hora_corte_str = hora_corte_obj.strftime("%H:%M")
        else:
            hora_corte_str = str(hora_corte_obj)[:5]

        valores = {
            "nombre_cliente": cliente["nombre_cliente"],
            "documento_cliente": cliente["documento_cliente"],
            "telefono_cliente": cliente["telefono_cliente"] or "",
            "correo_cliente": cliente["correo_cliente"] or "",
            "direccion_cliente": cliente["direccion_cliente"] or "",
            "moneda": cliente["moneda"],
            "limite_credito": f"{float(cliente['limite_credito']):.2f}",
            "plazo_maximo": cliente["plazo_maximo"],
            "tipo_tasa": cliente["tipo_tasa"],
            "tasa_interes": f"{float(cliente['tasa_interes']):.7f}",
            "periodo_tasa": cliente["periodo_tasa"],
            "capitalizacion": cliente["capitalizacion"] or "",
            "dia_corte": cliente["dia_corte"],
            "hora_corte": hora_corte_str,
            "dia_pago": cliente["dia_pago"],
            "tipo_tasa_moratoria": cliente["tipo_tasa_moratoria"],
            "tasa_moratoria": f"{float(cliente['tasa_moratoria']):.7f}",
            "periodo_tasa_moratoria": cliente["periodo_mora"],
            "capitalizacion_mora": cliente["cap_mora"] or "",
        }

        error = None
        if request.method == "POST":
            f = request.form
            error = validar_datos_contacto(f) or validar_tasas(f)

            if not error:
                try:
                    hora_corte = datetime.strptime(f["hora_corte"], "%H:%M").time()
                    cur.execute("""
                        UPDATE Cliente
                        SET nombre_cliente    = %s,
                            documento_cliente = %s,
                            telefono_cliente  = %s,
                            correo_cliente    = %s,
                            direccion_cliente = %s
                        WHERE id_cliente = %s
                          AND id_tienda = %s
                    """, (
                        f["nombre_cliente"], f["documento_cliente"],
                        f["telefono_cliente"] or None, f["correo_cliente"] or None,
                        f["direccion_cliente"] or None, id_cliente, session["id_tienda"]
                    ))
                    cur.execute("""
                        UPDATE Configuracion_Credito
                        SET moneda         = %s,
                            limite_credito = %s,
                            plazo_maximo   = %s,
                            tipo_tasa      = %s,
                            tasa_interes   = %s,
                            periodo_tasa   = %s,
                            capitalizacion = %s,
                            dia_corte      = %s,
                            hora_corte     = %s,
                            dia_pago       = %s
                        WHERE id_cliente = %s
                    """, (
                        f["moneda"], float(f["limite_credito"]), int(f["plazo_maximo"]),
                        f["tipo_tasa"], float(f["tasa_interes"]), f["periodo_tasa"],
                        f["capitalizacion"] or None, int(f["dia_corte"]), hora_corte,
                        int(f["dia_pago"]), id_cliente
                    ))
                    cur.execute("""
                        UPDATE Configuracion_Mora
                        SET tipo_tasa_moratoria = %s,
                            tasa_moratoria      = %s,
                            periodo_tasa        = %s,
                            capitalizacion      = %s
                        WHERE id_cliente = %s
                    """, (
                        f["tipo_tasa_moratoria"], float(f["tasa_moratoria"]),
                        f["periodo_tasa_moratoria"], f["capitalizacion_mora"] or None, id_cliente
                    ))
                    conexion.commit()
                    flash("Condiciones del cliente guardadas correctamente.")
                    return redirect(url_for("clientes"))
                except Exception as e:
                    conexion.rollback()
                    error = f"No se pudo guardar el cliente: {e}"

            valores = f
    finally:
        cur.close()
        conexion.close()

    return render_template("cliente_form.html", error=error, f=valores, cliente=cliente)


@app.route("/clientes/<int:id_cliente>/estado", methods=["POST"])
@login_requerido(["NEGOCIO"])
def cliente_estado(id_cliente):
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT estado FROM Cliente WHERE id_cliente = %s AND id_tienda = %s",
            (id_cliente, session["id_tienda"])
        )
        fila = cur.fetchone()
        if fila is None:
            abort(404)

        if fila["estado"] == "Activo":
            hoy = date.today()
            ciclos, _ = ciclos_pendientes(cur, id_cliente, session["id_tienda"], hoy)
            cuotas = cuotas_pendientes(cur, id_cliente, session["id_tienda"], hoy)
            if ciclos or cuotas:
                flash("No se puede dar de baja a un cliente con deudas pendientes. Cancela primero sus deudas.")
                return redirect(url_for("clientes"))

        nuevo = "Inactivo" if fila["estado"] == "Activo" else "Activo"
        cur.execute(
            "UPDATE Cliente SET estado = %s WHERE id_cliente = %s AND id_tienda = %s",
            (nuevo, id_cliente, session["id_tienda"])
        )
        conexion.commit()
        flash("Cliente dado de baja." if nuevo == "Inactivo" else "Cliente reactivado.")
    finally:
        cur.close()
        conexion.close()
    return redirect(url_for("clientes"))


@app.route("/tiendas")
@login_requerido(["SISTEMA"])
def tiendas():
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT t.id_tienda, t.nombre_comercial, t.giro, t.administrador, t.telefono, t.estado,
                   (SELECT u.usuario FROM Usuario u
                    WHERE u.id_tienda = t.id_tienda AND u.rol = 'NEGOCIO'
                    ORDER BY u.id_usuario LIMIT 1) AS usuario,
                   (SELECT COUNT(*) FROM Cliente c WHERE c.id_tienda = t.id_tienda) AS n_clientes
            FROM Tienda t
            ORDER BY t.estado, t.nombre_comercial
        """)
        lista = cur.fetchall()
    finally:
        cur.close()
        conexion.close()
    aviso = session.pop("aviso_clave", None)
    return render_template("tiendas.html", tiendas=lista, aviso=aviso)


@app.route("/tiendas/nueva", methods=["GET", "POST"])
@app.route("/tiendas/<int:id_tienda>/editar", methods=["GET", "POST"])
@login_requerido(["SISTEMA"])
def tienda_form(id_tienda=None):
    conexion = obtener_conexion()
    cur = conexion.cursor(dictionary=True)
    tienda = None
    valores = {}
    error = None
    guardado = False
    aviso = None

    try:
        if id_tienda:
            cur.execute("""
                SELECT t.id_tienda, t.nombre_comercial, t.giro, t.direccion, t.telefono,
                       t.correo, t.administrador, t.estado,
                       (SELECT u.usuario FROM Usuario u
                        WHERE u.id_tienda = t.id_tienda AND u.rol = 'NEGOCIO'
                        ORDER BY u.id_usuario LIMIT 1) AS usuario
                FROM Tienda t WHERE t.id_tienda = %s
            """, (id_tienda,))
            tienda = cur.fetchone()
            if tienda is None:
                abort(404)
            valores = {
                "nombre_comercial": tienda["nombre_comercial"],
                "giro": tienda["giro"],
                "direccion": tienda["direccion"] or "",
                "telefono": tienda["telefono"] or "",
                "correo": tienda["correo"] or "",
                "administrador": tienda["administrador"],
            }

        if request.method == "POST":
            f = request.form
            valores = f
            try:
                datos = (
                    f["nombre_comercial"], f["giro"], f["direccion"] or None,
                    f["telefono"] or None, f["correo"] or None, f["administrador"]
                )

                if tienda:
                    cur.execute("""
                        UPDATE Tienda
                        SET nombre_comercial = %s, giro = %s, direccion = %s, telefono = %s,
                            correo = %s, administrador = %s
                        WHERE id_tienda = %s
                    """, datos + (id_tienda,))
                else:
                    cur.execute("SELECT COUNT(*) AS total FROM Usuario WHERE usuario = %s", (f["usuario"],))
                    if cur.fetchone()["total"] > 0:
                        raise ValueError("Ese usuario ya existe, elige otro")

                    cur.execute("""
                        INSERT INTO Tienda (nombre_comercial, giro, direccion, telefono, correo,
                                            administrador, estado)
                        VALUES (%s, %s, %s, %s, %s, %s, 'Activa')
                    """, datos)
                    nueva_id = cur.lastrowid

                    clave_temporal = secrets.token_urlsafe(6)
                    cur.execute("""
                        INSERT INTO Usuario (usuario, contrasena_hash, rol, id_tienda)
                        VALUES (%s, %s, 'NEGOCIO', %s)
                    """, (f["usuario"], generate_password_hash(clave_temporal), nueva_id))
                    aviso = {"usuario": f["usuario"], "clave": clave_temporal}

                conexion.commit()
                guardado = True
            except ValueError as e:
                error = str(e)
            except Exception as e:
                conexion.rollback()
                error = f"No se pudo guardar el negocio: {e}"
    finally:
        cur.close()
        conexion.close()

    if guardado:
        if aviso:
            session["aviso_clave"] = aviso
        flash("Negocio guardado correctamente.")
        return redirect(url_for("tiendas"))
    return render_template("tienda_form.html", error=error, tienda=tienda, v=valores)


@app.route("/tiendas/<int:id_tienda>/estado", methods=["POST"])
@login_requerido(["SISTEMA"])
def tienda_estado(id_tienda):
    conexion = obtener_conexion()
    cur = conexion.cursor()
    try:
        cur.execute("""
            UPDATE Tienda
            SET estado = CASE WHEN estado = 'Activa' THEN 'Inactiva' ELSE 'Activa' END
            WHERE id_tienda = %s
        """, (id_tienda,))
        conexion.commit()
    finally:
        cur.close()
        conexion.close()
    flash("Estado del negocio actualizado.")
    return redirect(url_for("tiendas"))


if __name__ == "__main__":
    app.run(debug=True)
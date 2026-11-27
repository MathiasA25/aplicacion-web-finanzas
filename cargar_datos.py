from datetime import time
from werkzeug.security import generate_password_hash
from db import obtener_conexion


def cargar():
    conexion = obtener_conexion()
    cur = conexion.cursor()

    # Evita duplicar los datos si el script se ejecuta dos veces
    cur.execute("SELECT COUNT(*) FROM Tienda")
    if cur.fetchone()[0] > 0:
        print("Ya hay datos cargados. No se hizo nada.")
        conexion.close()
        return

    # 1. Tienda
    cur.execute("""
        INSERT INTO Tienda (nombre_comercial, giro, direccion, telefono, correo, administrador, estado)
        OUTPUT INSERTED.id_tienda
        VALUES (?, ?, ?, ?, ?, ?, 'Activa')
    """, ("Bodega Don Luis", "Bodega", "Av. del Ejercito 100, Lima",
          "901020002", "luis@gmail.com", "Luis Ramirez"))
    id_tienda = cur.fetchone()[0]

    # 2. Usuarios: administrador del sistema, del negocio y el cliente
    def crear_usuario(usuario, clave, rol, id_tienda_usuario):
        cur.execute("""
            INSERT INTO Usuario (usuario, contrasena_hash, rol, id_tienda)
            OUTPUT INSERTED.id_usuario
            VALUES (?, ?, ?, ?)
        """, (usuario, generate_password_hash(clave), rol, id_tienda_usuario))
        return cur.fetchone()[0]

    crear_usuario("admin", "admin12345", "SISTEMA", None)
    crear_usuario("luis.ramirez", "luis12345", "NEGOCIO", id_tienda)
    id_usuario_maria = crear_usuario("maria.torres", "maria12345", "CLIENTE", id_tienda)

    # 3. Cliente: Maria Torres
    cur.execute("""
        INSERT INTO Cliente (nombre_cliente, documento_cliente, telefono_cliente,
                             correo_cliente, direccion_cliente, id_tienda, id_usuario)
        OUTPUT INSERTED.id_cliente
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, ("Maria Torres", "DNI 00000001", "900000001", "maria@example.com",
          "Av. de Ejemplo 120, Lima", id_tienda, id_usuario_maria))
    id_cliente = cur.fetchone()[0]

    # 4. Condiciones de credito (2% mensual efectiva, corte dia 20, pago dia 26)
    cur.execute("""
        INSERT INTO Configuracion_Credito (moneda, limite_credito, plazo_maximo, tipo_tasa,
            tasa_interes, periodo_tasa, capitalizacion, dia_corte, hora_corte,
            dia_pago, periodo_gracia, id_cliente)
        VALUES ('PEN', 500, 3, 'Efectiva', 2, 'Mensual', NULL, 20, ?, 26, 0, ?)
    """, (time(23, 59, 59), id_cliente))

    # 5. Condiciones de mora (1% mensual efectiva)
    cur.execute("""
        INSERT INTO Configuracion_Mora (tipo_tasa_moratoria, tasa_moratoria,
            periodo_tasa, capitalizacion, id_cliente)
        VALUES ('Efectiva', 1, 'Mensual', NULL, ?)
    """, (id_cliente,))

    # 6. Productos del catalogo
    productos = [
        ("Arroz extra - Campo", "Producto", "Campo", "Distribuidora Sol", "kg", 4.50, 5.00, "AMBAS"),
        ("Leche evaporada - Valle", "Producto", "Valle", "Distribuidora Sol", "Lata", 4.00, 4.50, "FIN_DE_MES"),
    ]
    for nombre, tipo, marca, proveedor, unidad, contado, credito, modalidad in productos:
        cur.execute("""
            INSERT INTO Producto_Servicio (nombre, tipo, marca, proveedor, unidad_medida,
                precio_contado, precio_credito, modalidad_permitida, id_tienda)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (nombre, tipo, marca, proveedor, unidad, contado, credito, modalidad, id_tienda))

    conexion.commit()
    conexion.close()
    print("Datos de ejemplo cargados correctamente.")


if __name__ == "__main__":
    cargar()
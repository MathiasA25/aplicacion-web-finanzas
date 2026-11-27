# Cuentas por cobrar — Gestión de crédito para negocios

Aplicación web para que un negocio (bodega, minimarket, etc.) venda a crédito a sus clientes y controle lo que le deben: compras a fin de mes o en cuotas, intereses compensatorios, mora, pagos y estados de cuenta.

Trabajo final del curso de Finanzas. Construida con **Flask** (Python) y **SQL Server**.

---

## Qué hace la aplicación

La aplicación tiene tres tipos de usuario (rol). Cada uno ve un menú distinto:

| Rol | Quién es | Qué puede hacer |
|---|---|---|
| `SISTEMA` | Administrador de la plataforma | Crear, editar y dar de baja negocios (tiendas) y crear el usuario administrador de cada uno |
| `NEGOCIO` | Administrador de un negocio | Clientes, productos y servicios, nueva compra a crédito, estados de cuenta, cronogramas y registro de pagos |
| `CLIENTE` | Cliente del negocio | Consultar su deuda, compras y pagos (solo lectura) |

### Pantallas

- **Tiendas** (SISTEMA): alta, edición, baja y reactivación de negocios. Un negocio dado de baja no puede iniciar sesión (ni su administrador ni sus clientes).
- **Clientes** (NEGOCIO): alta con condiciones de crédito y de mora, edición, baja y reactivación. No se puede dar de baja a un cliente con deudas pendientes.
- **Productos y servicios** (NEGOCIO): catálogo con precio al contado y a crédito, modalidad permitida e imagen opcional.
- **Nueva compra**: compra a crédito en una de dos modalidades, **un pago a fin de mes** o **en cuotas**, con validación del límite de crédito.
- **Estados de cuenta**: deuda por ciclo de fin de mes, con interés compensatorio, días de mora e interés moratorio.
- **Cronogramas**: cronograma de cuotas de cada compra en cuotas.
- **Pagos**: pago total de una deuda con prelación (1. interés moratorio, 2. interés compensatorio, 3. capital).
- **Mi cuenta** (CLIENTE): deuda total, próximo vencimiento, estado, compras y pagos.

Cada formulario tiene una ayuda debajo de cada campo.

### Reglas del negocio

- Cada cliente tiene su propia configuración: moneda, límite de crédito, plazo máximo en cuotas, tasa compensatoria (efectiva o nominal, con su periodo y capitalización), día y hora de corte, día de pago y tasa moratoria.
- Las compras hechas después del día y hora de corte pasan al ciclo siguiente.
- En las compras en cuotas se capitalizan los días de gracia hasta el primer vencimiento y luego se genera el cronograma.
- La mora se calcula por los días de atraso hasta la fecha de pago.
- El límite de crédito se valida con la deuda viva: compras a fin de mes pendientes más el capital pendiente de las compras en cuotas.
- No se aceptan pagos parciales, y la fecha de pago no puede ser futura.
- Los cálculos financieros están en `finanzas.py`, separados de la aplicación web.

---

## Tecnologías

- Python 3.12
- Flask
- pyodbc (conexión a SQL Server, sin ORM: las consultas son SQL escrito a mano)
- SQL Server 2022 (Developer) y SQL Server Management Studio
- HTML + CSS (plantillas Jinja2)

---

## Cómo ejecutarlo

### 1. Requisitos

- Python 3.12 o similar
- SQL Server y SQL Server Management Studio (SSMS)
- **ODBC Driver 17 for SQL Server** (en Windows suele venir instalado). Para comprobarlo:

```
python -c "import pyodbc; print(pyodbc.drivers())"
```

### 2. Clonar el proyecto e instalar las librerías

```
git clone <URL-del-repositorio>
cd <carpeta-del-repositorio>
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Crear la base de datos

1. Abre SSMS y conéctate a tu servidor.
2. Crea la base de datos vacía:

```sql
CREATE DATABASE finanzas_database;
```

3. Abre el archivo `database/base_de_datos.sql`, cambia a la base `finanzas_database` y ejecútalo (F5). Crea todas las tablas.

### 4. Revisar la conexión

Abre `db.py` y comprueba la cadena de conexión:

```python
CADENA_CONEXION = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=localhost;"
    "DATABASE=finanzas_database;"
    "Trusted_Connection=yes;"
    "TrustServerCertificate=yes;"
)
```

- Si tu SQL Server tiene otro nombre o instancia (por ejemplo `localhost\SQLEXPRESS`), cambia `SERVER`.
- La conexión usa autenticación de Windows (`Trusted_Connection=yes`). Si usas usuario y contraseña de SQL Server, reemplázala por `UID=...;PWD=...;`.
- Para probar la conexión sola: `python db.py`.

### 5. Cargar los datos de ejemplo

```
python cargar_datos.py
```

Crea un negocio de ejemplo (**Bodega Don Luis**), tres usuarios, un cliente con sus condiciones de crédito y dos productos. Si ya hay datos, no hace nada, así que es seguro correrlo dos veces.

### 6. Iniciar la aplicación

```
python app.py
```

Abre `http://127.0.0.1:5000` en el navegador.

---

## Cuentas de prueba

Estas cuentas las crea `cargar_datos.py`:

| Usuario | Contraseña | Rol | Qué verás |
|---|---|---|---|
| `admin` | `admin12345` | SISTEMA | Menú **Tiendas** (administración de la plataforma) |
| `luis.ramirez` | `luis12345` | NEGOCIO | Menú de **Bodega Don Luis**: Clientes, Productos, Nueva compra, Estados de cuenta, Cronogramas y Pagos |
| `maria.torres` | `maria12345` | CLIENTE | **Mi cuenta** de Maria Torres (cliente de Bodega Don Luis) |

Notas:

- Los clientes y negocios que se crean desde la aplicación reciben una **contraseña temporal generada automáticamente**. Se muestra una sola vez al guardar, así que hay que anotarla.
- Las demás cuentas que aparecen en las capturas del informe (`juan.perez`, `ana.quispe`) se crearon a mano durante las pruebas y **no vienen con el script de datos**. Si las necesitas, créalas desde la aplicación.

### Recorrido sugerido para probarla

1. Entra como `admin`, la contraseña es admin12345 y crea un negocio nuevo con su usuario administrador. Anota la contraseña temporal.
2. Entra como `luis.ramirez`, crea un cliente (por ejemplo Juan Perez) y revisa la ayuda de cada campo. La contraseña temporal es luis12345
3. En **Nueva compra** registra una compra a fin de mes y otra en cuotas.
4. Revisa el **Estado de cuenta** y el **Cronograma**.
5. En **Pagos** cancela una deuda y comprueba el desglose de interés moratorio, interés compensatorio y capital.
6. Entra como `maria.torres` y mira **Mi cuenta**. La contraseña temporal es maria12345
7. Como `admin`, da de baja un negocio y comprueba que su administrador ya no puede entrar.

---

## Estructura del proyecto

```
.
├── app.py                  # Rutas y lógica de la aplicación web
├── db.py                   # Conexión a SQL Server
├── finanzas.py             # Cálculos financieros (tasas, cronograma, mora)
├── cargar_datos.py         # Datos de ejemplo y cuentas de prueba
├── requirements.txt        # Librerías de Python
├── database/
│   └── base_de_datos.sql   # Script de las tablas
├── templates/              # Pantallas HTML (Jinja2)
│   ├── base.html           # Diseño común y menú lateral por rol
│   ├── login.html
│   ├── tiendas.html / tienda_form.html
│   ├── clientes.html / cliente_form.html
│   ├── productos.html / producto_form.html
│   ├── compra_nueva.html
│   ├── estado_cuenta.html
│   ├── cronogramas.html
│   ├── pagos.html
│   └── mi_cuenta.html
└── static/
    ├── style.css
    └── productos/          # Imágenes de productos subidas desde la app
```

### Tablas principales

`Tienda`, `Usuario`, `Cliente`, `Configuracion_Credito`, `Configuracion_Mora`, `Producto_Servicio`, `Compra_Credito`, `Detalle_Compra`, `Cronograma_Cuotas` y `Pago`.

---

## Limitaciones conocidas

- Dar de baja un negocio bloquea el siguiente inicio de sesión, pero no cierra las sesiones que ya estaban abiertas.
- No hay pantalla para cambiar o restablecer contraseñas.
- Los intereses de las compras a fin de mes y la mora se calculan con la tasa vigente del cliente; si se cambia su tasa, esas compras se recalculan. El cronograma de las compras en cuotas sí queda fijo al comprar.
- La aplicación se ejecuta con `debug=True` y una clave secreta fija en `app.py`, pensado para demostración. Para publicarla habría que cambiar ambas cosas.

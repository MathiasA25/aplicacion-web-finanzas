import pyodbc

CADENA_CONEXION = (
"DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=localhost;"
    "DATABASE=finanzas_database;"
    "Trusted_Connection=yes;"
    "TrustServerCertificate=yes;"
)

def obtener_conexion():
    return pyodbc.connect(CADENA_CONEXION)

if __name__ == '__main__':
    conexion = obtener_conexion()
    cursor = conexion.cursor()
    cursor.execute("SELECT DB_NAME()")
    print(cursor.fetchone()[0])
    conexion.close()

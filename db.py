import os
import mysql.connector

def obtener_conexion():
    host = os.getenv("MYSQLHOST", "localhost")
    port = int(os.getenv("MYSQLPORT", "3306"))
    user = os.getenv("MYSQLUSER", "root")
    password = os.getenv("MYSQLPASSWORD", "")
    database = os.getenv("MYSQLDATABASE", "railway")

    return mysql.connector.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
    )


if __name__ == "__main__":
    conexion = obtener_conexion()
    cursor = conexion.cursor()
    cursor.execute("SELECT DATABASE()")
    print(cursor.fetchone()[0])
    cursor.close()
    conexion.close()
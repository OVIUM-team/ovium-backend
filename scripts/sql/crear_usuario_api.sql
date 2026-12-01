/*
  Crea el usuario limitado de la API (ovium_api) en SQL Server / Amazon RDS.

  - Se ejecuta UNA vez con el usuario maestro (admin). Es repetible: no borra nada
    y no cambia la contraseña de un login que ya existe.
  - La API usa ovium_api (solo leer y escribir datos). Migraciones y seed: admin.
  - La contraseña NO va en este archivo. sqlcmd la toma de la variable de entorno
    OVIUM_API_PASSWORD (ver docs abajo). No uses comillas simples en la contraseña.

  Uso (Linux/EC2, con sqlcmd y las variables de entorno ya cargadas):
    sqlcmd -S <endpoint-rds>,1433 -U admin -d master -C -b -i scripts/sql/crear_usuario_api.sql

  Variables de entorno:
    OVIUM_API_PASSWORD  contraseña del login ovium_api (obligatoria)
    SQLCMDPASSWORD      contraseña de admin (si no está, sqlcmd la pide)
*/

:setvar DB_NAME "Ovium"
:setvar API_LOGIN "ovium_api"
:on error exit

SET NOCOUNT ON;

-- 1) Base de datos: RDS para SQL Server no crea una base inicial.
IF DB_ID(N'$(DB_NAME)') IS NULL
BEGIN
    PRINT N'Creando la base $(DB_NAME)...';
    CREATE DATABASE [$(DB_NAME)];
END
ELSE
    PRINT N'La base $(DB_NAME) ya existe; no se modifica.';
GO

-- 2) Login a nivel servidor (la contraseña llega por variable de entorno).
IF SUSER_ID(N'$(API_LOGIN)') IS NULL
BEGIN
    PRINT N'Creando el login $(API_LOGIN)...';
    CREATE LOGIN [$(API_LOGIN)]
        WITH PASSWORD = N'$(OVIUM_API_PASSWORD)',
             DEFAULT_DATABASE = [$(DB_NAME)],
             CHECK_POLICY = ON,
             CHECK_EXPIRATION = OFF;
END
ELSE
    PRINT N'El login $(API_LOGIN) ya existe; no se cambia su contraseña.';
GO

-- 3) Usuario en la base, solo con lectura y escritura de datos (sin DDL).
USE [$(DB_NAME)];
GO

IF DATABASE_PRINCIPAL_ID(N'$(API_LOGIN)') IS NULL
BEGIN
    PRINT N'Creando el usuario $(API_LOGIN) en $(DB_NAME)...';
    CREATE USER [$(API_LOGIN)] FOR LOGIN [$(API_LOGIN)] WITH DEFAULT_SCHEMA = dbo;
END
GO

ALTER ROLE db_datareader ADD MEMBER [$(API_LOGIN)];
ALTER ROLE db_datawriter ADD MEMBER [$(API_LOGIN)];
GO

-- 4) Solo admin mueve las migraciones. Si alembic_version aún no existe
--    (migraciones sin correr), vuelve a ejecutar este script después.
IF OBJECT_ID(N'dbo.alembic_version', N'U') IS NOT NULL
BEGIN
    DENY INSERT, UPDATE, DELETE ON dbo.alembic_version TO [$(API_LOGIN)];
    PRINT N'alembic_version protegida contra escritura de $(API_LOGIN).';
END
ELSE
    PRINT N'AVISO: dbo.alembic_version no existe todavía. Corre las migraciones con admin y vuelve a ejecutar este script.';
GO

-- 5) Verificación: roles del usuario y que NO pueda crear tablas.
SELECT r.name AS rol
FROM sys.database_role_members m
JOIN sys.database_principals r ON r.principal_id = m.role_principal_id
JOIN sys.database_principals u ON u.principal_id = m.member_principal_id
WHERE u.name = N'$(API_LOGIN)'
ORDER BY r.name;

EXECUTE AS USER = N'$(API_LOGIN)';
SELECT
    HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'CREATE TABLE') AS puede_crear_tablas,  -- esperado 0
    HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'SELECT')       AS puede_leer,          -- esperado 1
    HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'INSERT')       AS puede_escribir;      -- esperado 1
REVERT;
GO

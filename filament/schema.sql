SET XACT_ABORT ON;
SET NOCOUNT ON;
SET ARITHABORT ON;

IF OBJECT_ID(N'dbo.Variant', N'U') IS NULL
    CREATE TABLE dbo.Variant (
        id int IDENTITY PRIMARY KEY,
        material nvarchar(80) NOT NULL,
        manufacturer nvarchar(120) NOT NULL,
        color nvarchar(80) NOT NULL,
        diameter decimal(5,2) NOT NULL CHECK (diameter > 0),
        barcode nvarchar(120) COLLATE Latin1_General_100_BIN2 NULL,
        stock int NOT NULL CHECK (stock >= 0),
        target int NULL CHECK (target >= 0)
    );

IF COL_LENGTH(N'dbo.Variant', N'location') IS NULL
    ALTER TABLE dbo.Variant ADD location nvarchar(120) NULL;

IF COL_LENGTH(N'dbo.Variant', N'archived') IS NULL
    ALTER TABLE dbo.Variant ADD archived bit NOT NULL CONSTRAINT DF_Variant_Archived DEFAULT (0);

IF COL_LENGTH(N'dbo.Variant', N'mass_grams') IS NULL
    ALTER TABLE dbo.Variant ADD mass_grams int NULL
        CONSTRAINT CK_Variant_MassGrams CHECK (mass_grams > 0);

IF COLUMNPROPERTY(OBJECT_ID(N'dbo.Variant'), N'barcode', 'AllowsNull') = 0
BEGIN
    ALTER TABLE dbo.Variant DROP CONSTRAINT UQ_Variant_Barcode;
    ALTER TABLE dbo.Variant ALTER COLUMN barcode nvarchar(120) COLLATE Latin1_General_100_BIN2 NULL;
END;

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.Variant') AND name = N'UQ_Variant_Barcode'
)
    CREATE UNIQUE INDEX UQ_Variant_Barcode ON dbo.Variant(barcode) WHERE barcode IS NOT NULL;

IF OBJECT_ID(N'dbo.Movement', N'U') IS NULL
    CREATE TABLE dbo.Movement (
        id bigint IDENTITY PRIMARY KEY,
        variant_id int NOT NULL REFERENCES dbo.Variant(id),
        kind varchar(12) NOT NULL CHECK (kind IN ('opening', 'receipt', 'usage', 'adjustment')),
        difference int NOT NULL,
        balance int NOT NULL CHECK (balance >= 0),
        booked_at datetime2(0) NOT NULL DEFAULT SYSUTCDATETIME()
    );

IF COL_LENGTH(N'dbo.Movement', N'previous_balance') IS NULL
    ALTER TABLE dbo.Movement ADD previous_balance AS (balance - difference) PERSISTED;

IF COL_LENGTH(N'dbo.Movement', N'note') IS NULL
    ALTER TABLE dbo.Movement ADD note nvarchar(500) NULL;

IF COL_LENGTH(N'dbo.Movement', N'booked_by') IS NULL
    ALTER TABLE dbo.Movement ADD booked_by nvarchar(100) NULL;

IF COL_LENGTH(N'dbo.Movement', N'mass_grams') IS NULL
    ALTER TABLE dbo.Movement ADD mass_grams int NULL;

IF OBJECT_ID(N'dbo.CK_Movement_MassGrams', N'C') IS NULL
    EXEC(N'ALTER TABLE dbo.Movement ADD CONSTRAINT CK_Movement_MassGrams
        CHECK (mass_grams IS NULL OR (kind = ''receipt'' AND mass_grams > 0));');

IF OBJECT_ID(N'dbo.Employee', N'U') IS NULL
    CREATE TABLE dbo.Employee (
        id int IDENTITY PRIMARY KEY,
        display_name nvarchar(100) NOT NULL
    );

IF NOT EXISTS (
    SELECT 1 FROM sys.indexes WHERE object_id = OBJECT_ID(N'dbo.Movement') AND name = N'IX_Movement_Variant'
)
    CREATE INDEX IX_Movement_Variant ON dbo.Movement(variant_id, id);

EXEC(N'CREATE OR ALTER PROCEDURE dbo.DeleteVariant @variant_id int
AS
BEGIN
    SET NOCOUNT ON;
    DELETE FROM dbo.Variant
    WHERE id = @variant_id
    AND NOT EXISTS (SELECT 1 FROM dbo.Movement WHERE variant_id = @variant_id);
END');

IF USER_ID(N'filament_app') IS NULL
    CREATE USER filament_app FOR LOGIN filament_app;

IF OBJECT_ID(N'dbo.TeamDesign', N'U') IS NULL
    CREATE TABLE dbo.TeamDesign (
        id tinyint NOT NULL PRIMARY KEY CHECK (id = 1),
        settings nvarchar(max) NOT NULL DEFAULT N'{}' CHECK (ISJSON(settings) = 1),
        background varchar(37) NULL,
        logo varchar(37) NULL,
        revision rowversion NOT NULL
    );

IF COL_LENGTH(N'dbo.TeamDesign', N'logo_dark') IS NULL
BEGIN
    ALTER TABLE dbo.TeamDesign ADD logo_dark varchar(37) NULL;
    EXEC(N'UPDATE dbo.TeamDesign SET logo_dark = logo WHERE logo IS NOT NULL;');
END;

IF COL_LENGTH(N'dbo.TeamDesign', N'background_dark') IS NULL
BEGIN
    ALTER TABLE dbo.TeamDesign ADD background_dark varchar(37) NULL;
    EXEC(N'UPDATE dbo.TeamDesign SET background_dark = background WHERE background IS NOT NULL;');
END;

EXEC(N'
    DECLARE @retired TABLE (name varchar(37));
    INSERT @retired VALUES (''desktop''), (''full-hd''), (''full-hd-aktuell''), (''full-hd-wiweb''),
        (''full-hd-modern''), (''full-hd-modern-logo''), (''4k-modern-logo'');
    UPDATE dbo.TeamDesign SET background = NULL WHERE background IN (SELECT name FROM @retired);
    UPDATE dbo.TeamDesign SET background_dark = NULL WHERE background_dark IN (SELECT name FROM @retired);
');

IF NOT EXISTS (SELECT 1 FROM dbo.TeamDesign WHERE id = 1)
    INSERT dbo.TeamDesign (id) VALUES (1);

GRANT SELECT ON dbo.TeamDesign TO filament_app;
EXEC(N'GRANT UPDATE (settings, background, background_dark, logo, logo_dark) ON dbo.TeamDesign TO filament_app;');

IF OBJECT_ID(N'dbo.TeamCredentials', N'U') IS NULL
    CREATE TABLE dbo.TeamCredentials (
        id tinyint NOT NULL PRIMARY KEY CHECK (id = 1),
        password_hash varchar(512) NULL,
        session_version bigint NOT NULL DEFAULT (0)
    );

IF NOT EXISTS (SELECT 1 FROM dbo.TeamCredentials WHERE id = 1)
    INSERT dbo.TeamCredentials (id) VALUES (1);

GRANT SELECT ON dbo.TeamCredentials TO filament_app;
GRANT UPDATE (password_hash, session_version) ON dbo.TeamCredentials TO filament_app;
GRANT SELECT, INSERT ON dbo.Variant TO filament_app;
EXEC(N'GRANT UPDATE (material, manufacturer, color, diameter, barcode, stock, target, location, archived, mass_grams) ON dbo.Variant TO filament_app;');
GRANT SELECT, INSERT ON dbo.Movement TO filament_app;
GRANT SELECT, INSERT, DELETE ON dbo.Employee TO filament_app;
GRANT UPDATE (display_name) ON dbo.Employee TO filament_app;
GRANT EXECUTE ON dbo.DeleteVariant TO filament_app;

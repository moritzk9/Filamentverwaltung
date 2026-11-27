SET XACT_ABORT ON;
SET NOCOUNT ON;

IF OBJECT_ID(N'dbo.Variant', N'U') IS NULL
    CREATE TABLE dbo.Variant (
        id int IDENTITY PRIMARY KEY,
        material nvarchar(80) NOT NULL,
        manufacturer nvarchar(120) NOT NULL,
        color nvarchar(80) NOT NULL,
        diameter decimal(5,2) NOT NULL CHECK (diameter > 0),
        barcode nvarchar(120) COLLATE Latin1_General_100_BIN2 NOT NULL,
        stock int NOT NULL CHECK (stock >= 0),
        target int NULL CHECK (target >= 0),
        CONSTRAINT UQ_Variant_Barcode UNIQUE (barcode)
    );

IF OBJECT_ID(N'dbo.Movement', N'U') IS NULL
    CREATE TABLE dbo.Movement (
        id bigint IDENTITY PRIMARY KEY,
        variant_id int NOT NULL REFERENCES dbo.Variant(id),
        kind varchar(12) NOT NULL CHECK (kind IN ('opening', 'receipt', 'usage', 'adjustment')),
        difference int NOT NULL,
        balance int NOT NULL CHECK (balance >= 0),
        booked_at datetime2(0) NOT NULL DEFAULT SYSUTCDATETIME()
    );

IF USER_ID(N'filament_app') IS NULL
    CREATE USER filament_app FOR LOGIN filament_app;

GRANT SELECT, INSERT ON dbo.Variant TO filament_app;
GRANT UPDATE (material, manufacturer, color, diameter, barcode, stock, target) ON dbo.Variant TO filament_app;
GRANT SELECT, INSERT ON dbo.Movement TO filament_app;

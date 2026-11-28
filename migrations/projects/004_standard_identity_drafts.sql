-- Existing rows were written by the GB/T 32151.34 editor and Excel adapter only.
ALTER TABLE projects ADD COLUMN standard_id TEXT NOT NULL DEFAULT 'gbt_32151_34_2024';
ALTER TABLE projects ADD COLUMN standard_version TEXT NOT NULL DEFAULT '2024';
ALTER TABLE accounting_units ADD COLUMN portable_draft_json TEXT;

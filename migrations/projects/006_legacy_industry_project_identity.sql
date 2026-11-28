-- Recover the standard identity persisted by the 53-catalog baseline before
-- projects had explicit standard columns. Rewrite only identity metadata when
-- every nonempty canonical input agrees, preserving input/record bytes.
WITH canonical_units AS (
    SELECT project_id,
           CASE WHEN json_valid(canonical_input_json) THEN canonical_input_json END AS envelope
      FROM accounting_units
     WHERE canonical_input_json IS NOT NULL
), industry_units AS (
    SELECT project_id,
           CASE WHEN json_extract(envelope, '$.codec') = 'ghgtool.standard_input'
                     AND json_extract(envelope, '$.version') = 2
                     AND json_type(envelope, '$.standard_id') = 'text'
                     AND json_type(envelope, '$.standard_version') = 'text'
                     AND json_type(envelope, '$.payload.standard') = 'text'
                     AND json_extract(envelope, '$.payload.standard') = json_extract(envelope, '$.standard_id')
                     AND json_extract(envelope, '$.standard_id') GLOB 'gbt_32151_[0-9]*_[0-9][0-9][0-9][0-9]'
                     AND substr(json_extract(envelope, '$.standard_id'), -4) = json_extract(envelope, '$.standard_version')
                THEN json_extract(envelope, '$.standard_id') END AS industry_id,
           json_extract(envelope, '$.standard_version') AS edition
      FROM canonical_units
), unambiguous_projects AS (
    SELECT project_id, min(industry_id) AS industry_id, min(edition) AS edition
      FROM industry_units
     GROUP BY project_id
    HAVING count(industry_id) = count(*) AND min(industry_id) = max(industry_id)
)
UPDATE projects
   SET (standard_id, standard_version) = (
       SELECT industry_id, edition FROM unambiguous_projects WHERE project_id = projects.project_id
   )
 WHERE standard_id = 'gbt_32151_34_2024' AND standard_version = '2024'
   AND project_id IN (SELECT project_id FROM unambiguous_projects);

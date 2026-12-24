{% macro generate_schema_name(custom_schema_name, node) -%}
  {%- set namespace = var('validation_namespace', '') -%}
  {%- if namespace -%}
    {%- if not modules.re.fullmatch('[a-z][a-z0-9_]{0,23}', namespace) -%}
      {{ exceptions.raise_compiler_error('Invalid validation_namespace') }}
    {%- endif -%}
    {%- if var('raw_source_schema', none) is none or var('raw_source_table', none) is none -%}
      {{ exceptions.raise_compiler_error('Validation requires explicit raw_source_schema and raw_source_table') }}
    {%- endif -%}
    {%- if not modules.re.fullmatch('[a-z][a-z0-9_]{0,62}', var('raw_source_schema'))
        or not modules.re.fullmatch('[a-z][a-z0-9_]{0,62}', var('raw_source_table')) -%}
      {{ exceptions.raise_compiler_error('Invalid validation source identifier') }}
    {%- endif -%}
    {%- set base = custom_schema_name if custom_schema_name is not none else target.schema -%}
    {%- if not modules.re.fullmatch('[a-z][a-z0-9_]{0,29}', base | trim) -%}
      {{ exceptions.raise_compiler_error('Invalid validation output schema') }}
    {%- endif -%}
    {%- if ('validation_' ~ namespace ~ '_' ~ (base | trim)) | length > 63 -%}
      {{ exceptions.raise_compiler_error('Validation schema exceeds PostgreSQL identifier length') }}
    {%- endif -%}
    {{ 'validation_' ~ namespace ~ '_' ~ (base | trim) }}
  {%- elif custom_schema_name is none -%}
    {{ target.schema }}
  {%- else -%}
    {{ custom_schema_name | trim }}
  {%- endif %}
{%- endmacro %}

{% macro overall_mart_grants() %}
  {# Grant only after the separately approved restricted API migration. #}
  {% if not var('validation_namespace', '') %}
    {{ return({'select': ['healthcare_api']}) }}
  {% endif %}
  {{ return({}) }}
{% endmacro %}

{% macro restrict_overall_mart() %}
  {# This aggregate must not extend NL-to-SQL access or PUBLIC access. #}
  {{ return('revoke all privileges on table ' ~ this ~ ' from public, healthcare_nl2sql_reader') }}
{% endmacro %}

{% macro mart_grants() %}
  {# Validation outputs must not be granted to the production reader. #}
  {% if var('validation_namespace', '') %}
    {{ return({}) }}
  {% else %}
    {{ return({'select': [var('mart_reader_role', 'healthcare_nl2sql_reader'), 'healthcare_api']}) }}
  {% endif %}
{% endmacro %}

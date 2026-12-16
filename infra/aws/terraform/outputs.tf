output "application_url" {
  value = "http://${aws_lb.main.dns_name}"
}
output "api_docs_url" {
  value = "http://${aws_lb.main.dns_name}/docs"
}
output "s3_bucket_name" {
  value = aws_s3_bucket.artifacts.bucket
}
output "ecr_api_repository" {
  value = aws_ecr_repository.api.repository_url
}
output "ecr_ui_repository" {
  value = aws_ecr_repository.ui.repository_url
}
output "ecs_cluster_name" {
  value = aws_ecs_cluster.main.name
}
output "database_endpoint" {
  value = aws_db_instance.main.address
}
output "database_secret_arn" {
  value     = aws_secretsmanager_secret.db.arn
  sensitive = true
}

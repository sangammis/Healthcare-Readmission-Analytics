variable "aws_region" {
  type    = string
  default = "ap-south-1"
}
variable "project_name" {
  type    = string
  default = "healthcare-readmission"
}
variable "environment" {
  type    = string
  default = "dev"
}
variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}
variable "container_cpu" {
  type    = number
  default = 256
}
variable "container_memory" {
  type    = number
  default = 512
}
variable "api_desired_count" {
  type        = number
  default     = 0
  description = "Keep zero until the first immutable images are deployed."
}
variable "ui_desired_count" {
  type    = number
  default = 0
}
variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}
variable "db_allocated_storage" {
  type    = number
  default = 20
}
variable "db_name" {
  type    = string
  default = "healthcare"
}
variable "db_username" {
  type    = string
  default = "healthcare_app"
}
variable "allowed_ingress_cidrs" {
  type        = list(string)
  default     = ["127.0.0.1/32"]
  description = "Restrict the public ALB to trusted client CIDRs."
}
variable "assign_public_ip" {
  type        = bool
  default     = true
  description = "Development mode only. Set false with NAT enabled for private ECS tasks."
}
variable "enable_nat_gateway" {
  type        = bool
  default     = false
  description = "Adds a billable NAT Gateway for private ECS task egress."
}
variable "enable_deletion_protection" {
  type    = bool
  default = false
}

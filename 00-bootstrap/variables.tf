variable "aws_region" {
  description = "AWS region for the Terraform state bucket"
  type        = string
  default     = "ap-northeast-2"
}

variable "project_name" {
  description = "Project name used for resource naming and tags"
  type        = string
  default     = "emr-platform"
}

variable "team_name" {
  description = "Team name used for resource tags"
  type        = string
  default     = "AWS4"
}

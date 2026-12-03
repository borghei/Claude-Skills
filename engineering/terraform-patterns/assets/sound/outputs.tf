output "security_group_id" {
  description = "ID of the application security group"
  value       = aws_security_group.app.id
}

output "db_password_arn" {
  description = "ARN of the stored database credential"
  value       = aws_db_instance.main.master_user_secret[0].secret_arn
  sensitive   = true
}
